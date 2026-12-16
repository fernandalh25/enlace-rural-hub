"""Carga histórica de cuotas y pagos de un semestre (archivo conciliado por Mesa).

`revisar` no escribe nada. `aplicar` escribe todo en la transacción de la sesión; quien
llama decide si hace commit. Es el procedimiento controlado para cargar la historia de un
semestre cerrado: no reabre el periodo.

Lo que crea, todo ligado a la importación:
- una cuota asignada por persona;
- sus obligaciones (una por parcialidad en la ordinaria; una sola en la especial; ninguna
  en la de $0);
- un pago HISTORICO por cada columna de pago distinta de cero: sin fecha y sin movimiento
  de caja, porque el archivo no trae fechas ni comprobantes y no se inventan;
- las aplicaciones de cada pago, de la obligación más antigua a la más reciente;
- el ajuste de redondeo de la liquidación, que no es ingreso;
- los antecedentes de personas fuera del padrón y, si se pide, el cumplimiento histórico
  de las rifas del semestre (sin ingresos).
"""

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.etl_cuotas.esquema import FilaCuota, FilaExcluido, FilaSaldoHistorico, validar
from app.etl_cuotas.lectura import HOJAS, clave, leer
from app.etl_presupuesto.carga import ALIAS_COMUNIDADES, _codigo_periodo
from app.etl_presupuesto.errores import ArchivoInvalidoError
from app.models import (
    AjusteFinanciero,
    AplicacionPago,
    Comunidad,
    CorteImportado,
    CuotaAsignada,
    Importacion,
    Integrante,
    IntegranteMicroproyecto,
    IntegrantePeriodo,
    IntegranteRol,
    Microproyecto,
    Obligacion,
    Pago,
    Periodo,
    PresupuestoSemestral,
    Rifa,
    RifaParticipacion,
    Rol,
    SaldoHistorico,
    VencimientoCuota,
)
from app.models.enums import (
    EstadoRifaParticipacion,
    OrigenPago,
    TipoAjuste,
    TipoCuota,
    TipoImportacion,
)
from app.services.auditoria import registrar_auditoria
from app.services.periodos import bloquear_periodo

DecisionRifas = Literal["cumplidas", "sin"] | None

# Conceptos numéricos de la hoja control_importacion que se comparan con lo calculado.
CONTROL: dict[str, str] = {
    "Integrantes en padrón oficial": "padron",
    "Integrantes incluidos en carga financiera": "integrantes",
    "Excluidos de carga financiera por falta de registro": "excluidos",
    "Cuota ordinaria oficial": "cuota_ordinaria",
    "Cuotas especiales de última brigada": "ultima_brigada",
    "Cuotas cero": "cuotas_cero",
    "Cuotas asignadas totales": "cuotas_asignadas",
    "Pagos conciliados totales": "total_pagado",
    "Ajuste de liquidación (no efectivo)": "ajustes",
    "Deuda pendiente total": "deuda_pendiente",
    "Saldo a favor histórico fuera del padrón": "saldo_fuera_padron",
}
ETIQUETAS_TOTALES = {
    "padron": "Integrantes en el padrón",
    "integrantes": "Integrantes con cuota",
    "excluidos": "Excluidos (sin registro de pagos)",
    "cuota_ordinaria": "Cuota ordinaria",
    "ultima_brigada": "Cuotas de última brigada",
    "cuotas_cero": "Cuotas de $0",
    "cuotas_asignadas": "Cuotas asignadas",
    "total_pagado": "Total pagado",
    "ajustes": "Ajustes de liquidación",
    "deuda_pendiente": "Adeudo pendiente",
    "saldo_a_favor": "Saldo a favor (padrón)",
    "saldo_fuera_padron": "Saldo a favor fuera del padrón",
}

MOTIVOS = {
    TipoCuota.ULTIMA_BRIGADA: "Cuota de última brigada (carga histórica)",
    TipoCuota.CUOTA_CERO: "Cuota de $0 (carga histórica)",
}


@dataclass
class ObligacionPlan:
    numero: int
    monto: Decimal
    fecha: date | None
    vencimiento_id: int | None
    pagado: Decimal = Decimal(0)
    ajuste: Decimal = Decimal(0)

    @property
    def pendiente(self) -> Decimal:
        return self.monto - self.ajuste - self.pagado


@dataclass
class Persona:
    """Una fila de saldos_cuotas ya ligada a su integrante, con su plan de carga."""

    fila: int
    integrante_id: int
    tipo: TipoCuota
    cuota: Decimal
    pagos: list[tuple[int, Decimal]]
    ajuste: Decimal
    deuda: Decimal
    saldo_a_favor: Decimal
    estado: str
    obligaciones: list[ObligacionPlan] = field(default_factory=list)
    # (índice del pago, índice de la obligación, monto)
    aplicaciones: list[tuple[int, int, Decimal]] = field(default_factory=list)
    # (índice de la obligación, saldo antes del ajuste)
    redondeo: tuple[int, Decimal] | None = None


@dataclass
class Historico:
    fila: int
    nombre: str
    comunidad_id: int | None
    microproyecto_id: int | None
    monto: Decimal
    fila_origen: int | None
    situacion: str | None
    nota: str | None


@dataclass
class Revision:
    checksum: str
    periodo_id: int | None = None
    periodo_codigo: str | None = None
    errores: list[str] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    conteos: dict[str, int] = field(default_factory=dict)
    personas: list[Persona] = field(default_factory=list)
    historicos: list[Historico] = field(default_factory=list)
    excluidos: list[int] = field(default_factory=list)
    totales: dict[str, Decimal] = field(default_factory=dict)
    control: dict[str, Decimal] = field(default_factory=dict)
    estados: dict[str, int] = field(default_factory=dict)
    rifas: list[tuple[int, str, int]] = field(default_factory=list)
    decision_rifas: DecisionRifas = None
    importacion_previa: int | None = None

    @property
    def valida(self) -> bool:
        return not self.errores

    @property
    def resultado(self) -> str:
        return "SIN_CAMBIOS" if self.importacion_previa else "NUEVO"

    def reporte(self) -> dict[str, Any]:
        """Lo que se guarda en importaciones.reporte. Sin nombres de personas."""
        return {
            "tipo": TipoImportacion.CUOTAS.value,
            "resultado": self.resultado,
            "conteos": self.conteos,
            "totales": {k: str(v) for k, v in self.totales.items()},
            "control": {k: str(v) for k, v in self.control.items()},
            "estados": self.estados,
            "excluidos_filas_padron": self.excluidos,
            "rifas": [codigo for _, codigo, _ in self.rifas],
            "decision_rifas": self.decision_rifas,
            "errores": self.errores,
            "advertencias": self.advertencias,
        }


class _Catalogos:
    def __init__(self, session: Session, revision: Revision):
        self.revision = revision
        self.comunidades = {
            clave(n): i for i, n in session.execute(select(Comunidad.id, Comunidad.nombre))
        }
        self.microproyectos = dict(
            session.execute(select(Microproyecto.codigo, Microproyecto.id)).all()
        )
        self.alias: Counter[str] = Counter()

    def comunidad(self, texto: str) -> int | None:
        llave = clave(texto)
        if llave in self.comunidades:
            return self.comunidades[llave]
        if llave in ALIAS_COMUNIDADES:
            self.alias[f"«{texto}» → {ALIAS_COMUNIDADES[llave]}"] += 1
            return self.comunidades.get(clave(ALIAS_COMUNIDADES[llave]))
        return None


def _padron(session: Session, periodo_id: int) -> dict[int, dict[str, Any]]:
    """Fila del padrón (carga de puntos del semestre) → datos vigentes del integrante."""
    filas = session.execute(
        select(
            CorteImportado.fila_origen,
            Integrante.id,
            Integrante.nombre,
            Integrante.comunidad_id,
            Microproyecto.id.label("mp"),
            Rol.codigo.label("rol"),
        )
        .join(IntegrantePeriodo, IntegrantePeriodo.id == CorteImportado.integrante_periodo_id)
        .join(Importacion, Importacion.id == CorteImportado.importacion_id)
        .join(Integrante, Integrante.id == IntegrantePeriodo.integrante_id)
        .outerjoin(
            IntegranteMicroproyecto,
            (IntegranteMicroproyecto.integrante_id == Integrante.id)
            & IntegranteMicroproyecto.hasta.is_(None),
        )
        .outerjoin(Microproyecto, Microproyecto.id == IntegranteMicroproyecto.microproyecto_id)
        .outerjoin(
            IntegranteRol,
            (IntegranteRol.integrante_id == Integrante.id) & IntegranteRol.hasta.is_(None),
        )
        .outerjoin(Rol, Rol.id == IntegranteRol.rol_id)
        .where(
            IntegrantePeriodo.periodo_id == periodo_id,
            Importacion.tipo == TipoImportacion.PUNTOS,
            Importacion.estado == "COMPLETADA",
        )
    ).all()
    return {f.fila_origen: f._asdict() for f in filas}


def _coincide(
    revision: Revision, cat: _Catalogos, donde: str, fila: FilaCuota | FilaExcluido,
    persona: dict[str, Any],
) -> bool:  # fmt: skip
    """La fila del archivo y la persona del padrón deben ser la misma (sin mostrar nombres)."""
    distintos = []
    if clave(fila.nombre) != clave(persona["nombre"]):
        distintos.append("nombre")
    if cat.comunidad(fila.comunidad) != persona["comunidad_id"]:
        distintos.append("comunidad")
    if cat.microproyectos.get(fila.microproyecto) != persona["mp"]:
        distintos.append("microproyecto")
    if isinstance(fila, FilaCuota) and fila.rol != persona["rol"]:
        distintos.append("rol")
    if distintos:
        revision.errores.append(
            f"{donde}: no coincide con la persona {persona['id']} del padrón "
            f"({', '.join(distintos)})"
        )
    return not distintos


def _planear(persona: Persona, vencimientos: list[VencimientoCuota], donde: str) -> str | None:
    """Obligaciones, aplicaciones y redondeo; comprueba que el resultado sea el del archivo."""
    if persona.tipo == TipoCuota.ORDINARIA:
        persona.obligaciones = [
            ObligacionPlan(v.numero, v.monto, v.fecha_limite, v.id) for v in vencimientos
        ]
    elif persona.tipo != TipoCuota.CUOTA_CERO:
        persona.obligaciones = [ObligacionPlan(1, persona.cuota, vencimientos[-1].fecha_limite, None)]

    for indice_pago, (_, monto) in enumerate(persona.pagos):
        restante = monto
        for indice, obligacion in enumerate(persona.obligaciones):
            if restante == 0:
                break
            parte = min(restante, obligacion.pendiente)
            if parte > 0:
                obligacion.pagado += parte
                persona.aplicaciones.append((indice_pago, indice, parte))
                restante -= parte

    if persona.ajuste > 0:
        abiertas = [i for i, o in enumerate(persona.obligaciones) if o.pendiente > 0]
        if not abiertas or persona.obligaciones[abiertas[-1]].pendiente < persona.ajuste:
            return f"{donde}: el ajuste de liquidación es mayor que lo que queda por pagar"
        indice = abiertas[-1]
        persona.redondeo = (indice, persona.obligaciones[indice].pendiente)
        persona.obligaciones[indice].ajuste += persona.ajuste

    deuda = sum((o.pendiente for o in persona.obligaciones), Decimal(0))
    aplicado = sum((m for *_, m in persona.aplicaciones), Decimal(0))
    a_favor = sum((m for _, m in persona.pagos), Decimal(0)) - aplicado
    if deuda != persona.deuda or a_favor != persona.saldo_a_favor:
        return (
            f"{donde}: con las parcialidades del semestre queda un adeudo de {deuda} y "
            f"{a_favor} a favor; el archivo dice {persona.deuda} y {persona.saldo_a_favor}"
        )
    return None


def _valor_control(texto: str | None) -> Decimal | None:
    if texto is None:
        return None
    try:
        return Decimal(texto.split()[0].replace(",", "").replace("$", ""))
    except (InvalidOperation, IndexError):
        return None


def revisar(session: Session, datos: bytes, *, rifas: DecisionRifas = None) -> Revision:
    revision = Revision(checksum=hashlib.sha256(datos).hexdigest(), decision_rifas=rifas)
    try:
        extraccion = leer(datos)
    except ArchivoInvalidoError as exc:
        revision.errores.extend(exc.errores)
        return revision

    filas: dict[str, list[Any]] = {h: [] for h in HOJAS if h != "control_importacion"}
    for hoja in filas:
        renglones = extraccion.renglones[hoja]
        revision.conteos[hoja] = len(renglones)
        for renglon in renglones:
            modelo, errores = validar(renglon)
            revision.errores.extend(errores)
            if modelo is not None:
                filas[hoja].append(modelo)
    control = {
        (r.valores.get("Concepto") or "").strip(): r.valores.get("Valor / instrucción")
        for r in extraccion.renglones["control_importacion"]
    }
    if revision.errores:
        return revision

    # ---- Periodo: uno solo en todo el archivo, y ya existente con su presupuesto.
    textos = {f.periodo for hoja in filas.values() for f in hoja}
    if control.get("Periodo"):
        textos.add(control["Periodo"].split()[0])
    codigos = {_codigo_periodo(t) for t in textos}
    if len(codigos) != 1 or None in codigos:
        revision.errores.append(f"El archivo debe tener un solo periodo válido: {sorted(textos)}")
        return revision
    codigo = codigos.pop()
    periodo = session.scalar(select(Periodo).where(Periodo.codigo == codigo))
    if periodo is None:
        revision.errores.append(f"El periodo {codigo} no existe (el ETL no crea periodos)")
        return revision
    revision.periodo_id, revision.periodo_codigo = periodo.id, codigo
    presupuesto = session.scalar(
        select(PresupuestoSemestral).where(PresupuestoSemestral.periodo_id == periodo.id)
    )
    if presupuesto is None:
        revision.errores.append(f"{codigo} no tiene presupuesto: carga antes la configuración")
        return revision

    previa = session.scalar(
        select(Importacion).where(
            Importacion.periodo_id == periodo.id,
            Importacion.tipo == TipoImportacion.CUOTAS,
            Importacion.estado == "COMPLETADA",
        )
    )
    if previa is not None:
        if previa.checksum_sha256 == revision.checksum:
            revision.importacion_previa = previa.id
            return revision
        revision.errores.append(
            f"{codigo} ya tiene una carga de cuotas (importación {previa.id}) con otro archivo. "
            "La historia se carga una sola vez; las correcciones son ajustes desde la API."
        )
        return revision

    # ---- Parcialidades del semestre.
    vencimientos = list(
        session.scalars(
            select(VencimientoCuota)
            .where(
                VencimientoCuota.periodo_id == periodo.id,
                VencimientoCuota.reemplazado_en.is_(None),
            )
            .order_by(VencimientoCuota.numero)
        )
    )
    if not vencimientos:
        revision.errores.append(f"{codigo} no tiene fechas de vencimiento")
        return revision
    if sum((v.monto for v in vencimientos), Decimal(0)) != presupuesto.cuota_total:
        revision.errores.append("Las parcialidades del semestre no suman la cuota ordinaria")
        return revision

    # ---- Padrón y personas.
    cat = _Catalogos(session, revision)
    padron = _padron(session, periodo.id)
    if not padron:
        revision.errores.append(f"{codigo} no tiene una carga de puntos (padrón) completada")
        return revision
    cuotas: list[FilaCuota] = filas["saldos_cuotas"]
    excluidos: list[FilaExcluido] = filas["excluidos_demo"]
    vistas: dict[int, str] = {}
    for fila in [*cuotas, *excluidos]:
        hoja = "saldos_cuotas" if isinstance(fila, FilaCuota) else "excluidos_demo"
        donde = f"{hoja}, fila {fila.fila}"
        if fila.fila_padron in vistas:
            revision.errores.append(
                f"{donde}: la fila {fila.fila_padron} del padrón ya aparece en {vistas[fila.fila_padron]}"
            )
            continue
        vistas[fila.fila_padron] = donde
        persona = padron.get(fila.fila_padron)
        if persona is None:
            revision.errores.append(f"{donde}: la fila {fila.fila_padron} no está en el padrón")
            continue
        if not _coincide(revision, cat, donde, fila, persona):
            continue
        if isinstance(fila, FilaExcluido):
            revision.excluidos.append(fila.fila_padron)
            continue
        if fila.tipo_cuota == TipoCuota.ORDINARIA and fila.cuota_asignada != presupuesto.cuota_total:
            revision.errores.append(
                f"{donde}: la cuota ordinaria es {fila.cuota_asignada} y la del semestre es "
                f"{presupuesto.cuota_total}. Configúrala antes: app.admin configurar-cuota"
            )
            continue
        nueva = Persona(
            fila=fila.fila, integrante_id=persona["id"], tipo=TipoCuota(fila.tipo_cuota),
            cuota=fila.cuota_asignada, pagos=fila.pagos, ajuste=fila.ajuste_liquidacion,
            deuda=fila.deuda_pendiente, saldo_a_favor=fila.saldo_a_favor, estado=fila.estado,
        )  # fmt: skip
        if error := _planear(nueva, vencimientos, donde):
            revision.errores.append(error)
            continue
        revision.personas.append(nueva)
    sin_decidir = sorted(set(padron) - set(vistas))
    if sin_decidir:
        revision.errores.append(
            "Filas del padrón que no están ni en saldos_cuotas ni en excluidos_demo: "
            + ", ".join(map(str, sin_decidir))
        )

    # ---- Antecedentes fuera del padrón.
    for h in filas["saldo_historico"]:
        h: FilaSaldoHistorico
        comunidad_id = cat.comunidad(h.comunidad) if h.comunidad else None
        if h.comunidad and comunidad_id is None:
            revision.errores.append(f"saldo_historico, fila {h.fila}: la comunidad no existe")
        mp = cat.microproyectos.get(h.microproyecto) if h.microproyecto else None
        if h.microproyecto and mp is None:
            revision.errores.append(f"saldo_historico, fila {h.fila}: el microproyecto no existe")
        revision.historicos.append(
            Historico(h.fila, h.nombre, comunidad_id, mp, h.saldo_a_favor,
                      h.fila_origen_pagos, h.situacion, h.nota)
        )  # fmt: skip

    # ---- Rifas del semestre: hay que decidir explícitamente.
    revision.rifas = [
        (r.id, r.codigo, r.boletos_por_integrante)
        for r in session.scalars(
            select(Rifa).where(Rifa.periodo_id == periodo.id, Rifa.estado != "CANCELADA")
        )
    ]
    if revision.rifas and rifas is None:
        revision.errores.append(
            f"{codigo} tiene rifas ({', '.join(c for _, c, _ in revision.rifas)}): indica "
            "--rifas-cumplidas (cumplimiento histórico, sin ingresos) o --sin-rifas"
        )

    if revision.errores:
        return revision
    _totales(revision, presupuesto.cuota_total, len(padron))
    _comparar_control(revision, control)
    for texto, veces in cat.alias.items():
        revision.advertencias.append(f"Comunidad traducida {texto} ({veces} filas)")
    if revision.excluidos:
        revision.advertencias.append(
            f"{len(revision.excluidos)} integrantes del padrón quedan fuera de la carga "
            "financiera (sin obligaciones); su historial de voluntariado no cambia"
        )
    if revision.historicos:
        revision.advertencias.append(
            f"{len(revision.historicos)} antecedentes fuera del padrón quedan pendientes de "
            "ligar a un integrante; no suman a ningún total"
        )
    revision.advertencias.append(
        "Los pagos históricos no tienen fecha ni movimiento de caja: cuentan para el estado "
        "de cuenta, no para el saldo de caja"
    )
    if periodo.estado == "CERRADO":
        revision.advertencias.append(f"{codigo} está cerrado en Voluntariado; la carga no lo reabre")
    return revision


def _totales(revision: Revision, cuota: Decimal, padron: int) -> None:
    p = revision.personas
    suma = lambda valores: sum(valores, Decimal(0))  # noqa: E731
    revision.totales = {
        "padron": Decimal(padron),
        "integrantes": Decimal(len(p)),
        "excluidos": Decimal(len(revision.excluidos)),
        "cuota_ordinaria": cuota,
        "ultima_brigada": Decimal(sum(1 for x in p if x.tipo == TipoCuota.ULTIMA_BRIGADA)),
        "cuotas_cero": Decimal(sum(1 for x in p if x.tipo == TipoCuota.CUOTA_CERO)),
        "cuotas_asignadas": suma(x.cuota for x in p),
        "total_pagado": suma(m for x in p for _, m in x.pagos),
        "ajustes": suma(x.ajuste for x in p),
        "deuda_pendiente": suma(x.deuda for x in p),
        "saldo_a_favor": suma(x.saldo_a_favor for x in p),
        "saldo_fuera_padron": suma(h.monto for h in revision.historicos),
    }
    revision.estados = dict(sorted(Counter(x.estado for x in p).items()))


def _comparar_control(revision: Revision, control: dict[str, str | None]) -> None:
    for concepto, llave in CONTROL.items():
        if concepto not in control:
            revision.errores.append(f"control_importacion: falta «{concepto}»")
            continue
        valor = _valor_control(control[concepto])
        if valor is None:
            revision.errores.append(f"control_importacion: «{concepto}» no es un número")
            continue
        revision.control[llave] = valor
        if valor != revision.totales[llave]:
            revision.errores.append(
                f"Total de control «{concepto}»: el archivo dice {valor}, "
                f"la carga daría {revision.totales[llave]}"
            )


def _importacion(session: Session, revision: Revision, origen: str, estado: str) -> Importacion:
    importacion = Importacion(
        periodo_id=revision.periodo_id,
        tipo=TipoImportacion.CUOTAS,
        commit_sha=origen,
        checksum_sha256=revision.checksum,
        estado=estado,
        filas_leidas=sum(revision.conteos.values()),
        reporte=revision.reporte(),
    )
    session.add(importacion)
    session.flush()
    return importacion


def aplicar(session: Session, revision: Revision, *, origen: str) -> Importacion | None:
    """Carga todo en una transacción. Devuelve None si el archivo ya estaba cargado."""
    if not revision.valida or revision.periodo_id is None:
        raise ValueError("La revisión tiene errores")
    if revision.importacion_previa:
        return None
    periodo_id = revision.periodo_id
    bloquear_periodo(session, periodo_id, exclusivo=True)
    importacion = _importacion(session, revision, origen, "COMPLETADA")
    motivo = f"Carga histórica {revision.periodo_codigo} (importación {importacion.id})"

    for p in revision.personas:
        cuota = CuotaAsignada(
            integrante_id=p.integrante_id, periodo_id=periodo_id, tipo=p.tipo, monto=p.cuota,
            motivo=MOTIVOS.get(p.tipo), importacion_id=importacion.id,
        )  # fmt: skip
        session.add(cuota)
        session.flush()
        obligaciones = [
            Obligacion(
                integrante_id=p.integrante_id, periodo_id=periodo_id, cuota_asignada_id=cuota.id,
                numero=o.numero, vencimiento_id=o.vencimiento_id, fecha_vencimiento=o.fecha,
                monto=o.monto, importacion_id=importacion.id,
            )  # fmt: skip
            for o in p.obligaciones
        ]
        pagos = [
            Pago(
                integrante_id=p.integrante_id, origen=OrigenPago.HISTORICO, monto=monto,
                periodo_recepcion_id=periodo_id, numero_origen=numero,
                importacion_id=importacion.id, nota=f"{motivo}, columna pago_{numero}",
            )  # fmt: skip
            for numero, monto in p.pagos
        ]
        session.add_all([*obligaciones, *pagos])
        session.flush()
        session.add_all(
            AplicacionPago(
                integrante_id=p.integrante_id, pago_id=pagos[ip].id,
                obligacion_id=obligaciones[io].id, monto=monto, importacion_id=importacion.id,
            )  # fmt: skip
            for ip, io, monto in p.aplicaciones
        )
        session.flush()
        if p.redondeo is not None:
            indice, anterior = p.redondeo
            session.add(
                AjusteFinanciero(
                    integrante_id=p.integrante_id, obligacion_id=obligaciones[indice].id,
                    tipo=TipoAjuste.REDONDEO, monto=-p.ajuste, saldo_anterior=anterior,
                    saldo_posterior=anterior - p.ajuste,
                    motivo=f"Ajuste de liquidación autorizado; no es ingreso. {motivo}",
                    importacion_id=importacion.id,
                )  # fmt: skip
            )
            session.flush()

    for h in revision.historicos:
        session.add(
            SaldoHistorico(
                periodo_id=periodo_id, nombre_origen=h.nombre, comunidad_id=h.comunidad_id,
                microproyecto_id=h.microproyecto_id, tipo="A_FAVOR", monto=h.monto,
                fila_origen=h.fila_origen, situacion=h.situacion, nota=h.nota,
                importacion_id=importacion.id,
            )  # fmt: skip
        )

    if revision.decision_rifas == "cumplidas":
        for rifa_id, _, boletos in revision.rifas:
            session.add_all(
                RifaParticipacion(
                    rifa_id=rifa_id, integrante_id=p.integrante_id, boletos_asignados=boletos,
                    estado=EstadoRifaParticipacion.CUMPLIDO, cumplimiento_historico=True,
                    importacion_id=importacion.id,
                )  # fmt: skip
                for p in revision.personas
            )
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=None,
        accion="IMPORTAR_CUOTAS",
        entidad="importaciones",
        entidad_id=importacion.id,
        despues={
            "periodo": revision.periodo_codigo,
            "totales": {k: str(v) for k, v in revision.totales.items()},
            "rifas": revision.decision_rifas,
        },
    )
    return importacion


def registrar_fallida(session: Session, revision: Revision, *, origen: str, motivo: str) -> None:
    """Deja constancia de una carga rechazada, si se pudo identificar el periodo."""
    if revision.periodo_id is None:
        return
    if motivo not in revision.errores:
        revision.errores.append(motivo)
    _importacion(session, revision, origen, "FALLIDA")


def contar_cargado(session: Session, importacion_id: int) -> dict[str, int]:
    """Filas creadas por una importación, para el reporte."""
    conteos = {}
    for nombre, modelo in (
        ("cuotas_asignadas", CuotaAsignada), ("obligaciones", Obligacion), ("pagos", Pago),
        ("aplicaciones_pago", AplicacionPago), ("ajustes_financieros", AjusteFinanciero),
        ("saldos_historicos", SaldoHistorico), ("rifa_participaciones", RifaParticipacion),
    ):  # fmt: skip
        conteos[nombre] = session.scalar(
            select(func.count()).select_from(modelo).where(modelo.importacion_id == importacion_id)
        )
    return conteos
