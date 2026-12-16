"""Transformación, validación contra la base y carga de la configuración del presupuesto.

`revisar` no escribe nada. `aplicar` escribe todo en la transacción de la sesión; quien
llama decide si hace commit. Nunca genera cuotas, pagos, gastos ni salidas con fecha: eso
lo hace Mesa desde la API cuando aprueba el semestre.
"""

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.etl_presupuesto.errores import ArchivoInvalidoError
from app.etl_presupuesto.esquema import (
    Base,
    FondoFila,
    GastoOperativo,
    Plan,
    RifaFila,
    Semestre,
    Tarifa,
    Vencimiento,
    validar,
)
from app.etl_presupuesto.lectura import HOJAS, clave, leer
from app.models import (
    Comunidad,
    ComunidadMicroproyecto,
    Fondo,
    FondoPeriodo,
    FondoResponsable,
    GastoOperativoConfig,
    Importacion,
    Integrante,
    IntegranteMicroproyecto,
    IntegranteRol,
    Microproyecto,
    Periodo,
    PlanTransporte,
    PresupuestoSemestral,
    Rifa,
    Rol,
    TarifaTransporte,
    VencimientoCuota,
)
from app.models.enums import (
    CodigoRol,
    EstadoPresupuesto,
    TipoBrigada,
    TipoFondo,
    TipoImportacion,
)
from app.services.auditoria import registrar_auditoria
from app.services.periodos import bloquear_periodo

# Escrituras del Excel que se resuelven a un nombre del catálogo (docs/presupuesto/decisiones.md).
ALIAS_COMUNIDADES = {"huehuetilla": "Huehuetlilla", "huehue": "Huehuetlilla"}
_PERIODO_LARGO = re.compile(r"^(\d{4})-([PO])$")
_PERIODO_CORTO = re.compile(r"^([PO])(\d{2})$")

# Rol con el que se propone a alguien como responsable inicial de un fondo.
ROLES_RESPONSABLES = (
    CodigoRol.COORDINADOR,
    CodigoRol.COORDINADOR_FAP,
    CodigoRol.COORDINADOR_COMUNIDAD,
)

ClaveBrigada = tuple[int, TipoBrigada, int]  # comunidad_id, tipo, plazas
ClaveFondo = tuple[int, int | None]  # comunidad_id, microproyecto_id (None = general)


@dataclass
class Contenido:
    """La configuración del semestre, con ids de la base. Es lo que se compara y se carga."""

    presupuesto: dict[str, Any] = field(default_factory=dict)
    vencimientos: dict[int, tuple[date, Decimal]] = field(default_factory=dict)
    tarifas: dict[ClaveBrigada, tuple[Decimal, bool]] = field(default_factory=dict)
    plan: dict[ClaveBrigada, int] = field(default_factory=dict)
    rifas: dict[str, tuple[str, int, Decimal, date | None, date | None, date | None]] = field(
        default_factory=dict
    )
    fondos: dict[ClaveFondo, Decimal] = field(default_factory=dict)
    gastos: dict[str, tuple[str, str, Decimal, Decimal]] = field(default_factory=dict)

    SECCIONES = ("vencimientos", "tarifas", "plan", "rifas", "fondos", "gastos")


@dataclass
class Revision:
    checksum: str
    conteos: dict[str, int] = field(default_factory=dict)
    ignoradas: list[str] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    periodo_id: int | None = None
    periodo_codigo: str | None = None
    contenido: Contenido = field(default_factory=Contenido)
    procedencia: dict[str, dict[int, str | None]] = field(default_factory=dict)
    reconciliacion: dict[str, Decimal] = field(default_factory=dict)
    # Estado del presupuesto en la base antes de cargar (None: no existe).
    estado_actual: str | None = None
    cambios: list[str] = field(default_factory=list)
    responsables: list[tuple[ClaveFondo, int, str]] = field(default_factory=list)
    nombres: dict[str, dict[int, str]] = field(default_factory=dict)

    @property
    def valida(self) -> bool:
        return not self.errores and bool(self.contenido.presupuesto)

    @property
    def resultado(self) -> str:
        if self.estado_actual is None:
            return "NUEVO"
        return "ACTUALIZADO" if self.cambios else "SIN_CAMBIOS"

    def etiqueta_fondo(self, llave: ClaveFondo) -> str:
        comunidad = self.nombres["comunidades"][llave[0]]
        mp = self.nombres["microproyectos"].get(llave[1], "general") if llave[1] else "general"
        return f"{comunidad} {mp}"

    def reporte(self) -> dict[str, Any]:
        """Lo que se guarda en importaciones.reporte. No contiene nombres de personas."""
        return {
            "tipo": TipoImportacion.PRESUPUESTO.value,
            "periodo": self.periodo_codigo,
            "resultado": self.resultado if self.valida else None,
            "conteos": self.conteos,
            "hojas_ignoradas": self.ignoradas,
            "reconciliacion": {k: str(v) for k, v in self.reconciliacion.items()},
            "cambios": self.cambios,
            "responsables_propuestos": [
                {"fondo": self.etiqueta_fondo(f), "integrante_id": i, "rol": r}
                for f, i, r in self.responsables
            ],
            "procedencia": {
                hoja: {str(fila): fuente for fila, fuente in filas.items()}
                for hoja, filas in self.procedencia.items()
            },
            "errores": self.errores,
            "advertencias": self.advertencias,
        }


# --------------------------------------------------------------------------- Revisión


def _codigo_periodo(texto: str) -> str | None:
    if m := _PERIODO_LARGO.match(texto.upper()):
        return f"{m.group(2)}{m.group(1)[2:]}"
    if m := _PERIODO_CORTO.match(texto.upper()):
        return texto.upper()
    return None


class _Catalogos:
    def __init__(self, session: Session, revision: Revision):
        self.revision = revision
        comunidades = session.execute(select(Comunidad.id, Comunidad.nombre)).all()
        self.comunidades = {clave(n): (i, n) for i, n in comunidades}
        self.microproyectos = dict(
            session.execute(select(Microproyecto.codigo, Microproyecto.id)).all()
        )
        self.combinaciones = set(
            session.execute(
                select(ComunidadMicroproyecto.comunidad_id, ComunidadMicroproyecto.microproyecto_id)
                .where(ComunidadMicroproyecto.activo)
            ).all()
        )
        revision.nombres = {
            "comunidades": {i: n for i, n in comunidades},
            "microproyectos": {i: c for c, i in self.microproyectos.items()},
        }
        self.alias_usados: Counter[tuple[str, str]] = Counter()

    def comunidad(self, texto: str, donde: str) -> int | None:
        llave = clave(texto)
        if llave in self.comunidades:
            return self.comunidades[llave][0]
        if llave in ALIAS_COMUNIDADES:
            nombre = ALIAS_COMUNIDADES[llave]
            if clave(nombre) in self.comunidades:
                self.alias_usados[(texto, nombre)] += 1
                return self.comunidades[clave(nombre)][0]
        self.revision.errores.append(f"{donde}: la comunidad «{texto}» no existe")
        return None

    def microproyecto(self, codigo: str, donde: str) -> int | None:
        if codigo in self.microproyectos:
            return self.microproyectos[codigo]
        self.revision.errores.append(f"{donde}: el microproyecto «{codigo}» no existe")
        return None


def _donde(fila: Base, hoja: str) -> str:
    return f"{hoja}, fila {fila.fila}"


def _unico(revision: Revision, vistos: dict, llave: Any, fila: Base, hoja: str) -> bool:
    if llave in vistos:
        revision.errores.append(
            f"{_donde(fila, hoja)}: repite la fila {vistos[llave]} ({hoja} no admite duplicados)"
        )
        return False
    vistos[llave] = fila.fila
    return True


def _transformar(
    session: Session, revision: Revision, filas: dict[str, list[Base]]
) -> None:
    c = revision.contenido
    cat = _Catalogos(session, revision)

    semestres: list[Semestre] = filas["semestres"]  # type: ignore[assignment]
    if len(semestres) != 1:
        revision.errores.append(f"semestres: debe tener 1 renglón y tiene {len(semestres)}")
        return
    semestre = semestres[0]
    codigo = _codigo_periodo(semestre.periodo)
    if codigo is None:
        revision.errores.append(
            f"semestres, fila {semestre.fila}: periodo «{semestre.periodo}» no es como 2026-O"
        )
        return
    periodo = session.scalar(select(Periodo).where(Periodo.codigo == codigo))
    if periodo is None:
        revision.errores.append(f"El periodo {codigo} no existe en la base (no se crea aquí)")
        return
    revision.periodo_id, revision.periodo_codigo = periodo.id, periodo.codigo
    for hoja, lista in filas.items():
        for fila in lista:
            if _codigo_periodo(fila.periodo) != codigo:
                revision.errores.append(
                    f"{_donde(fila, hoja)}: el periodo «{fila.periodo}» no es el de semestres"
                )

    c.presupuesto = {
        "cuota_total": semestre.cuota_total,
        "num_parcialidades": semestre.num_parcialidades,
        "cupo_minimo": semestre.cupo_minimo_demo,
        "capacidad_habitual": semestre.capacidad_habitual,
        "fase_habilitada": semestre.fase_habilitada,
    }
    if (semestre.naturaleza or "").casefold() == "demo":
        revision.advertencias.append(
            f"El archivo se marca como demo; se carga como configuración en borrador de {codigo}"
        )
    if semestre.saldo_inicial_mxn is None:
        revision.advertencias.append("Saldo inicial desconocido: queda «por confirmar», no en 0")
    else:
        revision.advertencias.append(
            "El saldo inicial del archivo no se carga: Mesa debe confirmarlo desde la API"
        )
    if semestre.fase_habilitada:
        revision.advertencias.append("FASE está habilitada, pero el submódulo aún no existe")

    # Vencimientos: 1..n consecutivos, fechas en orden y suma exacta.
    vencimientos: list[Vencimiento] = filas["vencimientos_cuotas"]  # type: ignore[assignment]
    vistos: dict = {}
    for v in vencimientos:
        if _unico(revision, vistos, v.numero_parcialidad, v, "vencimientos_cuotas"):
            c.vencimientos[v.numero_parcialidad] = (v.fecha_limite, v.monto_mxn)
    numeros = sorted(c.vencimientos)
    if numeros != list(range(1, semestre.num_parcialidades + 1)):
        revision.errores.append(
            f"vencimientos_cuotas: deben ser las parcialidades 1 a {semestre.num_parcialidades}"
        )
    fechas = [c.vencimientos[n][0] for n in numeros]
    if any(a >= b for a, b in zip(fechas, fechas[1:], strict=False)):
        revision.errores.append("vencimientos_cuotas: las fechas deben ir en orden ascendente")
    suma = sum((m for _, m in c.vencimientos.values()), Decimal(0))
    if suma != semestre.cuota_total:
        revision.errores.append(
            f"vencimientos_cuotas: suman {suma} y la cuota es {semestre.cuota_total}"
        )

    tarifas: list[Tarifa] = filas["tarifas_transporte"]  # type: ignore[assignment]
    vistos = {}
    for t in tarifas:
        comunidad_id = cat.comunidad(t.comunidad, _donde(t, "tarifas_transporte"))
        if comunidad_id is None:
            continue
        llave = (comunidad_id, t.tipo_brigada, t.plazas)
        if _unico(revision, vistos, llave, t, "tarifas_transporte"):
            c.tarifas[llave] = (t.costo_unitario_mxn, t.incluye_iva)

    planes: list[Plan] = filas["plan_transporte"]  # type: ignore[assignment]
    vistos = {}
    for p in planes:
        comunidad_id = cat.comunidad(p.comunidad, _donde(p, "plan_transporte"))
        if comunidad_id is None:
            continue
        llave = (comunidad_id, p.tipo_brigada, p.plazas)
        if not _unico(revision, vistos, llave, p, "plan_transporte"):
            continue
        if llave not in c.tarifas:
            revision.errores.append(
                f"plan_transporte, fila {p.fila}: no hay tarifa para {p.comunidad} "
                f"{p.tipo_brigada.value.lower()} de {p.plazas} plazas"
            )
            continue
        if p.plazas != semestre.capacidad_habitual:
            revision.advertencias.append(
                f"plan_transporte, fila {p.fila}: usa {p.plazas} plazas y la capacidad "
                f"habitual es {semestre.capacidad_habitual}"
            )
        c.plan[llave] = p.cantidad_planeada

    rifas: list[RifaFila] = filas["rifas"]  # type: ignore[assignment]
    vistos = {}
    for r in rifas:
        if _unico(revision, vistos, r.codigo_rifa, r, "rifas"):
            c.rifas[r.codigo_rifa] = (
                r.nombre, r.boletos_por_integrante, r.precio_boleto_mxn,
                r.fecha_anuncio, r.fecha_limite, r.fecha_rifa,
            )  # fmt: skip
            if not (r.fecha_anuncio and r.fecha_limite and r.fecha_rifa):
                revision.advertencias.append(
                    f"rifas, fila {r.fila}: fechas por definir (Mesa las configura)"
                )
    if not rifas:
        revision.advertencias.append("rifas: el semestre no tiene rifas")

    fondos: list[FondoFila] = filas["fondos"]  # type: ignore[assignment]
    vistos = {}
    for f in fondos:
        donde = _donde(f, "fondos")
        comunidad_id = cat.comunidad(f.comunidad, donde)
        mp_id = None
        if f.microproyecto is not None:
            mp_id = cat.microproyecto(f.microproyecto, donde)
            if mp_id is None:
                continue
            if comunidad_id is not None and (comunidad_id, mp_id) not in cat.combinaciones:
                revision.errores.append(
                    f"{donde}: {f.microproyecto} no existe en {f.comunidad} "
                    "(comunidad_microproyectos); no se crea automáticamente"
                )
                continue
        if comunidad_id is None:
            continue
        if not _unico(revision, vistos, (comunidad_id, mp_id), f, "fondos"):
            continue
        c.fondos[(comunidad_id, mp_id)] = f.asignacion_nueva_mxn
        if f.saldo_arrastre_mxn is not None:
            revision.advertencias.append(
                f"{donde}: el arrastre del archivo no se carga; Mesa debe conciliarlo"
            )
    sin_general = {i for i, _ in c.fondos} - {i for i, mp in c.fondos if mp is None}
    for comunidad_id in sorted(sin_general):
        nombre = revision.nombres["comunidades"][comunidad_id]
        revision.advertencias.append(f"fondos: {nombre} no tiene fondo general")

    gastos: list[GastoOperativo] = filas["gastos_operativos"]  # type: ignore[assignment]
    vistos = {}
    for g in gastos:
        if _unico(revision, vistos, g.codigo_concepto, g, "gastos_operativos"):
            c.gastos[g.codigo_concepto] = (
                g.concepto, g.periodicidad.value, g.costo_unitario_mxn, g.cantidad_semestre,
            )  # fmt: skip

    for (texto, nombre), veces in cat.alias_usados.items():
        revision.advertencias.append(
            f"«{texto}» se interpretó como «{nombre}», el nombre del catálogo ({veces} renglones)"
        )


def _conciliar(revision: Revision) -> None:
    c = revision.contenido
    transporte = {tipo: Decimal(0) for tipo in TipoBrigada}
    for llave, cantidad in c.plan.items():
        transporte[llave[1]] += cantidad * c.tarifas[llave][0]
    operacion = sum(
        ((costo * cantidad).quantize(Decimal("0.01")) for _, _, costo, cantidad in c.gastos.values()),
        Decimal(0),
    )
    generales = sum((m for (_, mp), m in c.fondos.items() if mp is None), Decimal(0))
    por_mp = sum((m for (_, mp), m in c.fondos.items() if mp is not None), Decimal(0))
    rifas = sum((b * p for _, b, p, *_ in c.rifas.values()), Decimal(0))
    revision.reconciliacion = {
        "transporte_simple": transporte[TipoBrigada.SIMPLE],
        "transporte_doble": transporte[TipoBrigada.DOBLE],
        "operacion": operacion,
        "fondos_generales": generales,
        "fondos_microproyecto": por_mp,
        "total_planeado": sum(transporte.values(), Decimal(0)) + operacion + generales + por_mp,
        "ingreso_objetivo_por_integrante": c.presupuesto["cuota_total"] + rifas,
    }


def _contenido_actual(session: Session, periodo_id: int) -> Contenido:
    actual = Contenido()
    p = session.scalar(
        select(PresupuestoSemestral).where(PresupuestoSemestral.periodo_id == periodo_id)
    )
    assert p is not None
    actual.presupuesto = {
        "cuota_total": p.cuota_total,
        "num_parcialidades": p.num_parcialidades,
        "cupo_minimo": p.cupo_minimo,
        "capacidad_habitual": p.capacidad_habitual,
        "fase_habilitada": p.fase_habilitada,
    }
    vigentes = select(VencimientoCuota).where(
        VencimientoCuota.periodo_id == periodo_id, VencimientoCuota.reemplazado_en.is_(None)
    )
    for v in session.scalars(vigentes):
        actual.vencimientos[v.numero] = (v.fecha_limite, v.monto)
    for t in session.scalars(
        select(TarifaTransporte).where(
            TarifaTransporte.periodo_id == periodo_id, TarifaTransporte.reemplazada_en.is_(None)
        )
    ):
        actual.tarifas[(t.comunidad_id, TipoBrigada(t.tipo_brigada), t.plazas)] = (
            t.monto, t.incluye_iva,
        )  # fmt: skip
    for pl in session.scalars(select(PlanTransporte).where(PlanTransporte.periodo_id == periodo_id)):
        actual.plan[(pl.comunidad_id, TipoBrigada(pl.tipo_brigada), pl.plazas)] = pl.cantidad
    for r in session.scalars(select(Rifa).where(Rifa.periodo_id == periodo_id)):
        actual.rifas[r.codigo] = (
            r.nombre, r.boletos_por_integrante, r.precio_boleto,
            r.fecha_anuncio, r.fecha_limite, r.fecha_sorteo,
        )  # fmt: skip
    for fondo, fp in session.execute(
        select(Fondo, FondoPeriodo)
        .join(FondoPeriodo, FondoPeriodo.fondo_id == Fondo.id)
        .where(FondoPeriodo.periodo_id == periodo_id)
    ):
        actual.fondos[(fondo.comunidad_id, fondo.microproyecto_id)] = fp.asignacion_nueva
    for g in session.scalars(
        select(GastoOperativoConfig).where(GastoOperativoConfig.periodo_id == periodo_id)
    ):
        if g.activo:
            actual.gastos[g.codigo] = (g.concepto, g.periodicidad, g.costo_unitario, g.cantidad_semestre)
    return actual


def _comparar(revision: Revision, actual: Contenido) -> None:
    nuevo = revision.contenido
    for campo, valor in nuevo.presupuesto.items():
        if actual.presupuesto[campo] != valor:
            revision.cambios.append(f"semestre.{campo}: {actual.presupuesto[campo]} → {valor}")
    for seccion in Contenido.SECCIONES:
        antes, despues = getattr(actual, seccion), getattr(nuevo, seccion)
        for llave in sorted(antes.keys() - despues.keys(), key=str):
            revision.errores.append(
                f"{seccion}: el archivo ya no trae {llave}; el ETL no quita filas "
                "(se retiran desde la API, con auditoría)"
            )
        for llave in sorted(despues.keys() - antes.keys(), key=str):
            revision.cambios.append(f"{seccion}: se agrega {llave}")
        for llave in sorted(antes.keys() & despues.keys(), key=str):
            if antes[llave] != despues[llave]:
                revision.cambios.append(f"{seccion} {llave}: {antes[llave]} → {despues[llave]}")


def _responsables(session: Session, revision: Revision) -> None:
    """Propone responsables iniciales a partir de los cargos actuales.

    Solo para fondos que nunca han tenido responsables: si Mesa ya retiró a alguien,
    el ETL no lo vuelve a poner. Las inconsistencias se reportan, no se corrigen.
    """
    fondos = revision.contenido.fondos
    con_historial = set(
        session.execute(
            select(Fondo.comunidad_id, Fondo.microproyecto_id).where(
                select(FondoResponsable.id).where(FondoResponsable.fondo_id == Fondo.id).exists()
            )
        ).all()
    )
    filas = session.execute(
        select(
            Integrante.id, Integrante.comunidad_id, Rol.codigo,
            IntegranteMicroproyecto.microproyecto_id,
        )  # fmt: skip
        .join(IntegranteRol, (IntegranteRol.integrante_id == Integrante.id) & IntegranteRol.hasta.is_(None))
        .join(Rol, Rol.id == IntegranteRol.rol_id)
        .outerjoin(
            IntegranteMicroproyecto,
            (IntegranteMicroproyecto.integrante_id == Integrante.id)
            & IntegranteMicroproyecto.hasta.is_(None),
        )
        .where(Integrante.activo)
        .order_by(Integrante.id)
    ).all()

    fap = revision.nombres["microproyectos"]
    cubiertos: set[ClaveFondo] = set()
    fuera_de_catalogo: list[int] = []
    combinaciones_activas = set(
        session.execute(
            select(ComunidadMicroproyecto.comunidad_id, ComunidadMicroproyecto.microproyecto_id)
            .where(ComunidadMicroproyecto.activo)
        ).all()
    )
    for integrante_id, comunidad_id, rol, mp_id in filas:
        if mp_id is not None and (comunidad_id, mp_id) not in combinaciones_activas:
            fuera_de_catalogo.append(integrante_id)
        if rol not in ROLES_RESPONSABLES:
            continue
        if rol == CodigoRol.COORDINADOR_COMUNIDAD:
            llave: ClaveFondo = (comunidad_id, None)
        else:
            if mp_id is None or (rol == CodigoRol.COORDINADOR_FAP and fap.get(mp_id) != "FAP"):
                revision.advertencias.append(
                    f"Integrante {integrante_id} ({rol}) no tiene un microproyecto compatible; "
                    "no se le asigna fondo"
                )
                continue
            llave = (comunidad_id, mp_id)
        if llave not in fondos:
            revision.advertencias.append(
                f"Integrante {integrante_id} ({rol}) coordina un fondo que no está en el archivo"
            )
            continue
        cubiertos.add(llave)
        if llave not in con_historial:
            revision.responsables.append((llave, integrante_id, rol))

    if fuera_de_catalogo:
        revision.advertencias.append(
            f"Datos reales que no coinciden con comunidad_microproyectos (no se modifican): "
            f"integrantes {', '.join(map(str, fuera_de_catalogo))}"
        )
    for llave in sorted(fondos.keys() - cubiertos - con_historial, key=str):
        revision.advertencias.append(
            f"Fondo {revision.etiqueta_fondo(llave)} sin responsable (Mesa lo asigna después)"
        )


def revisar(session: Session, datos: bytes, *, actualizar: bool = False) -> Revision:
    revision = Revision(checksum=hashlib.sha256(datos).hexdigest())
    try:
        extraccion = leer(datos)
    except ArchivoInvalidoError as exc:
        revision.errores.extend(exc.errores)
        return revision
    revision.ignoradas = extraccion.ignoradas

    filas: dict[str, list[Base]] = defaultdict(list)
    for hoja in HOJAS:
        renglones = extraccion.renglones[hoja]
        revision.conteos[hoja] = len(renglones)
        revision.procedencia[hoja] = {r.fila: r.valores.get("fuente") for r in renglones}
        for renglon in renglones:
            modelo, errores = validar(renglon)
            revision.errores.extend(errores)
            if modelo is not None:
                filas[hoja].append(modelo)
    if revision.errores:
        return revision

    _transformar(session, revision, filas)
    if revision.errores or revision.periodo_id is None:
        return revision
    _conciliar(revision)

    existente = session.scalar(
        select(PresupuestoSemestral.estado).where(
            PresupuestoSemestral.periodo_id == revision.periodo_id
        )
    )
    revision.estado_actual = existente
    if existente is not None:
        if existente != EstadoPresupuesto.BORRADOR:
            revision.errores.append(
                f"El presupuesto de {revision.periodo_codigo} está {existente}: "
                "el ETL ya no lo modifica (usa la API)"
            )
            return revision
        _comparar(revision, _contenido_actual(session, revision.periodo_id))
        if revision.cambios and not actualizar:
            revision.errores.append(
                f"El archivo cambia {len(revision.cambios)} valores del borrador; "
                "revisa los cambios y vuelve a ejecutar con --actualizar"
            )
    _responsables(session, revision)
    return revision


# --------------------------------------------------------------------------- Carga


def _auditar(session: Session, accion: str, entidad: str, entidad_id: int, antes=None, despues=None):
    def plano(valor: dict | None) -> dict | None:
        return None if valor is None else {k: str(v) for k, v in valor.items()}

    registrar_auditoria(
        session,
        usuario_id=None,
        accion=accion,
        entidad=entidad,
        entidad_id=entidad_id,
        antes=plano(antes),
        despues=plano(despues),
    )


def _importacion(session: Session, revision: Revision, origen: str, estado: str) -> Importacion:
    importacion = Importacion(
        periodo_id=revision.periodo_id,
        tipo=TipoImportacion.PRESUPUESTO,
        commit_sha=origen,
        checksum_sha256=revision.checksum,
        estado=estado,
        filas_leidas=sum(revision.conteos.values()),
        reporte=revision.reporte(),
    )
    session.add(importacion)
    session.flush()
    return importacion


def _editar(session: Session, fila, entidad: str, valores: dict[str, Any]) -> None:
    """Actualiza una fila de configuración con versión y auditoría, solo si cambia algo."""
    antes = {k: getattr(fila, k) for k in valores}
    if antes == valores:
        return
    for k, v in valores.items():
        setattr(fila, k, v)
    fila.version += 1
    fila.actualizado_por = None
    fila.actualizado_en = datetime.now(UTC)
    session.flush()
    _auditar(session, "ACTUALIZAR", entidad, fila.id, antes, valores)


def aplicar(session: Session, revision: Revision, *, origen: str) -> Importacion:
    """Carga o actualiza el borrador. Repetir el mismo archivo no duplica nada."""
    if not revision.valida or revision.periodo_id is None:
        raise ValueError("La revisión tiene errores")
    periodo_id = revision.periodo_id
    bloquear_periodo(session, periodo_id)
    c = revision.contenido

    importacion = _importacion(session, revision, origen, "COMPLETADA")
    if revision.resultado == "SIN_CAMBIOS" and not revision.responsables:
        return importacion

    presupuesto = session.scalar(
        select(PresupuestoSemestral)
        .where(PresupuestoSemestral.periodo_id == periodo_id)
        .with_for_update()
    )
    if presupuesto is None:
        presupuesto = PresupuestoSemestral(
            periodo_id=periodo_id, importacion_id=importacion.id, **c.presupuesto
        )
        session.add(presupuesto)
        session.flush()
        _auditar(session, "IMPORTAR", "presupuestos_semestrales", presupuesto.id, None, c.presupuesto)
    else:
        if presupuesto.estado != EstadoPresupuesto.BORRADOR:
            raise ValueError("El presupuesto ya no está en borrador")
        _editar(session, presupuesto, "presupuestos_semestrales", c.presupuesto)
        presupuesto.importacion_id = importacion.id

    vigentes = select(VencimientoCuota).where(
        VencimientoCuota.periodo_id == periodo_id, VencimientoCuota.reemplazado_en.is_(None)
    )
    existentes = {v.numero: v for v in session.scalars(vigentes)}
    for numero, (fecha_limite, monto) in sorted(c.vencimientos.items()):
        valores = {"fecha_limite": fecha_limite, "monto": monto}
        if numero in existentes:
            _editar(session, existentes[numero], "vencimientos_cuota", valores)
        else:
            session.add(VencimientoCuota(periodo_id=periodo_id, numero=numero, **valores))

    tarifas = {
        (t.comunidad_id, TipoBrigada(t.tipo_brigada), t.plazas): t
        for t in session.scalars(
            select(TarifaTransporte).where(
                TarifaTransporte.periodo_id == periodo_id, TarifaTransporte.reemplazada_en.is_(None)
            )
        )
    }
    for (comunidad_id, tipo, plazas), (monto, iva) in c.tarifas.items():
        actual = tarifas.get((comunidad_id, tipo, plazas))
        if actual is not None and (actual.monto, actual.incluye_iva) == (monto, iva):
            continue
        version = 1
        if actual is not None:
            # Las salidas ya hechas apuntan a la versión anterior: no se edita, se reemplaza.
            actual.reemplazada_en = datetime.now(UTC)
            version = actual.version + 1
            session.flush()
        nueva = TarifaTransporte(
            periodo_id=periodo_id, comunidad_id=comunidad_id, tipo_brigada=tipo.value,
            plazas=plazas, monto=monto, incluye_iva=iva, version=version,
        )  # fmt: skip
        session.add(nueva)
        session.flush()
        if actual is not None:
            _auditar(
                session, "REEMPLAZAR", "tarifas_transporte", nueva.id,
                {"tarifa_id": actual.id, "monto": actual.monto}, {"monto": monto},
            )  # fmt: skip

    planes = {
        (p.comunidad_id, TipoBrigada(p.tipo_brigada), p.plazas): p
        for p in session.scalars(select(PlanTransporte).where(PlanTransporte.periodo_id == periodo_id))
    }
    for (comunidad_id, tipo, plazas), cantidad in c.plan.items():
        if (comunidad_id, tipo, plazas) in planes:
            _editar(session, planes[(comunidad_id, tipo, plazas)], "plan_transporte", {"cantidad": cantidad})
        else:
            session.add(PlanTransporte(
                periodo_id=periodo_id, comunidad_id=comunidad_id, tipo_brigada=tipo.value,
                plazas=plazas, cantidad=cantidad,
            ))  # fmt: skip

    rifas = {r.codigo: r for r in session.scalars(select(Rifa).where(Rifa.periodo_id == periodo_id))}
    for codigo, (nombre, boletos, precio, anuncio, limite, sorteo) in c.rifas.items():
        valores = {
            "nombre": nombre, "boletos_por_integrante": boletos, "precio_boleto": precio,
            "fecha_anuncio": anuncio, "fecha_limite": limite, "fecha_sorteo": sorteo,
        }  # fmt: skip
        if codigo in rifas:
            _editar(session, rifas[codigo], "rifas", valores)
        else:
            session.add(Rifa(periodo_id=periodo_id, codigo=codigo, **valores))

    identidades = {
        (f.comunidad_id, f.microproyecto_id): f for f in session.scalars(select(Fondo))
    }
    del_periodo = {
        fp.fondo_id: fp
        for fp in session.scalars(select(FondoPeriodo).where(FondoPeriodo.periodo_id == periodo_id))
    }
    for (comunidad_id, mp_id), asignacion in c.fondos.items():
        fondo = identidades.get((comunidad_id, mp_id))
        if fondo is None:
            tipo_fondo = TipoFondo.GENERAL if mp_id is None else TipoFondo.MICROPROYECTO
            fondo = Fondo(comunidad_id=comunidad_id, microproyecto_id=mp_id, tipo=tipo_fondo.value)
            session.add(fondo)
            session.flush()
            identidades[(comunidad_id, mp_id)] = fondo
        if fondo.id in del_periodo:
            _editar(session, del_periodo[fondo.id], "fondos_periodo", {"asignacion_nueva": asignacion})
        else:
            session.add(FondoPeriodo(fondo_id=fondo.id, periodo_id=periodo_id, asignacion_nueva=asignacion))

    gastos = {
        g.codigo: g
        for g in session.scalars(select(GastoOperativoConfig).where(GastoOperativoConfig.periodo_id == periodo_id))
    }
    for codigo, (concepto, periodicidad, costo, cantidad) in c.gastos.items():
        valores = {
            "concepto": concepto, "periodicidad": periodicidad,
            "costo_unitario": costo, "cantidad_semestre": cantidad, "activo": True,
        }  # fmt: skip
        if codigo in gastos:
            _editar(session, gastos[codigo], "gastos_operativos_config", valores)
        else:
            session.add(GastoOperativoConfig(periodo_id=periodo_id, codigo=codigo, **valores))
    session.flush()

    for llave, integrante_id, rol in revision.responsables:
        responsable = FondoResponsable(fondo_id=identidades[llave].id, integrante_id=integrante_id)
        session.add(responsable)
        session.flush()
        _auditar(
            session, "ASIGNAR_RESPONSABLE", "fondo_responsables", responsable.id, None,
            {"fondo_id": identidades[llave].id, "integrante_id": integrante_id, "por_rol": rol},
        )  # fmt: skip
    return importacion


def registrar_fallida(session: Session, revision: Revision, *, origen: str, motivo: str) -> None:
    """Deja constancia de una carga rechazada, si se pudo identificar el periodo."""
    if revision.periodo_id is None:
        return
    if motivo not in revision.errores:
        revision.errores.append(motivo)
    _importacion(session, revision, origen, "FALLIDA")
