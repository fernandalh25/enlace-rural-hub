"""Planeación del semestre: configuración, cuota, aprobación, revisiones, cierre
financiero, tarifas, plan de transporte y supuestos de la demo.

Los servicios no hacen commit ni revisan roles: los endpoints o comandos comprueban antes
que quien hace el cambio pueda administrar finanzas (`puede_administrar_finanzas`).

Después de aprobar, cambiar la cuota, una tarifa o el plan es una **revisión
extraordinaria**: exige motivo y guarda una línea base nueva; las anteriores se conservan.
Las obligaciones ya generadas nunca cambian aquí: se corrigen con ajustes.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import (
    Actividad,
    AperturaCaja,
    AsignacionGasto,
    Comunidad,
    ComunidadMicroproyecto,
    CuotaAsignada,
    Fondo,
    FondoPeriodo,
    FondoResponsable,
    Gasto,
    GastoOperativoConfig,
    Integrante,
    Microproyecto,
    Obligacion,
    Periodo,
    PlanTransporte,
    PresupuestoSemestral,
    Reembolso,
    ReportePago,
    RevisionPresupuesto,
    SalidaBrigada,
    SupuestoProyeccion,
    TarifaTransporte,
    VencimientoCuota,
)
from app.models.enums import EstadoFinanciero, EstadoPresupuesto, TipoBrigada
from app.services.auditoria import registrar_auditoria
from app.services.errores import (
    ConflictoError,
    NoEncontradoError,
    ReglaDeNegocioError,
    ValidacionError,
)
from app.services.proyeccion import (
    CENTAVO,
    a_json,
    linea_base,
    lineas_transporte,
    parcialidades_vigentes,
    proyeccion_cuotas,
    proyectar,
    ultima_revision,
)

# `proyeccion_cuotas` se reexporta: el comando configurar-cuota la importa de aquí.
__all__ = ["proyeccion_cuotas"]

MAX_PARCIALIDADES = 12
MAX_CANTIDAD_PLAN = 30
VERSION_CAMBIADA = "Alguien más lo cambió; vuelve a cargar"


# --- Utilidades ---------------------------------------------------------------------


def ahora() -> datetime:
    return datetime.now(UTC)


def periodo_por_codigo(session: Session, codigo: str) -> Periodo:
    periodo = session.scalar(select(Periodo).where(Periodo.codigo == codigo))
    if periodo is None:
        raise NoEncontradoError(f"No existe el semestre {codigo}")
    return periodo


def bloquear_presupuesto(session: Session, codigo: str) -> PresupuestoSemestral:
    presupuesto = session.scalar(
        select(PresupuestoSemestral)
        .join(Periodo, Periodo.id == PresupuestoSemestral.periodo_id)
        .where(Periodo.codigo == codigo)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if presupuesto is None:
        raise NoEncontradoError(f"{codigo} no tiene presupuesto")
    return presupuesto


def exigir_version(objeto: Any, version: int | None) -> None:
    if version is None or objeto.version != version:
        raise ConflictoError(VERSION_CAMBIADA)


def tocar(objeto: Any, usuario_id: int | None, momento: datetime | None = None) -> None:
    objeto.version += 1
    objeto.actualizado_por = usuario_id
    objeto.actualizado_en = momento or ahora()


def exigir_finanzas_abiertas(presupuesto: PresupuestoSemestral) -> None:
    if presupuesto.estado_financiero == EstadoFinanciero.CERRADO:
        raise ReglaDeNegocioError("El semestre ya tiene cierre financiero; no se modifica")


def es_base_demo(session: Session) -> bool:
    return session.scalar(text("SELECT current_setting('enlace.entorno', true)")) == "demo"


def _motivo_de_revision(presupuesto: PresupuestoSemestral, motivo: str | None) -> str | None:
    """En un presupuesto aprobado, todo cambio de planeación es una revisión con motivo."""
    motivo = (motivo or "").strip() or None
    if presupuesto.estado == EstadoPresupuesto.APROBADO and motivo is None:
        raise ReglaDeNegocioError(
            "El presupuesto ya está aprobado: este cambio es una revisión extraordinaria "
            "y necesita un motivo"
        )
    return motivo


def registrar_revision(
    session: Session,
    presupuesto: PresupuestoSemestral,
    *,
    tipo: str,
    motivo: str | None,
    cambios: dict[str, Any] | None,
    usuario_id: int | None,
) -> RevisionPresupuesto:
    """Guarda la línea base del momento. Llama con el presupuesto bloqueado."""
    session.flush()
    numero = (
        session.scalar(
            select(func.max(RevisionPresupuesto.numero)).where(
                RevisionPresupuesto.periodo_id == presupuesto.periodo_id
            )
        )
        or 0
    ) + 1
    revision = RevisionPresupuesto(
        periodo_id=presupuesto.periodo_id,
        numero=numero,
        tipo=tipo,
        motivo=motivo,
        linea_base=linea_base(proyectar(session, presupuesto.periodo_id)),
        cambios=a_json(cambios) if cambios else None,
        creado_por=usuario_id,
    )
    session.add(revision)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion=f"REVISION_PRESUPUESTO_{tipo}",
        entidad="revisiones_presupuesto",
        entidad_id=revision.id,
        despues={"numero": numero, "tipo": tipo, "motivo": motivo,
                 "cifras": revision.linea_base["cifras"]},
    )
    return revision


@dataclass
class Resultado:
    """Lo que devuelve un cambio de planeación: la revisión creada (si el presupuesto
    estaba aprobado) y advertencias que no impiden el cambio."""

    revision: RevisionPresupuesto | None = None
    advertencias: list[str] = field(default_factory=list)
    datos: dict[str, Any] = field(default_factory=dict)


# --- Semestre -----------------------------------------------------------------------


def listar_semestres(session: Session) -> list[dict[str, Any]]:
    filas = session.execute(
        select(PresupuestoSemestral, Periodo)
        .join(Periodo, Periodo.id == PresupuestoSemestral.periodo_id)
        .order_by(Periodo.anio.desc(), Periodo.temporada)
    ).all()
    return [
        {
            "periodo": periodo.codigo,
            "estado": p.estado,
            "estado_financiero": p.estado_financiero,
            "estado_periodo": periodo.estado,
            "cuota_total": p.cuota_total,
            "version": p.version,
        }
        for p, periodo in filas
    ]


def detalle_semestre(session: Session, codigo: str) -> dict[str, Any]:
    periodo = periodo_por_codigo(session, codigo)
    p = session.scalar(
        select(PresupuestoSemestral).where(PresupuestoSemestral.periodo_id == periodo.id)
    )
    if p is None:
        raise NoEncontradoError(f"{codigo} no tiene presupuesto")
    apertura = session.scalar(select(AperturaCaja).where(AperturaCaja.periodo_id == periodo.id))
    responsables: dict[int, list[dict[str, Any]]] = {}
    for fondo_id, integrante_id, nombre in session.execute(
        select(FondoResponsable.fondo_id, Integrante.id, Integrante.nombre)
        .join(Integrante, Integrante.id == FondoResponsable.integrante_id)
        .where(FondoResponsable.hasta.is_(None))
        .order_by(Integrante.nombre)
    ):
        responsables.setdefault(fondo_id, []).append(
            {"integrante_id": integrante_id, "nombre": nombre}
        )
    fondos = [
        {
            "fondo_periodo_id": fp.id,
            "fondo_id": fondo.id,
            "comunidad": comunidad,
            "microproyecto": mp,
            "asignacion_nueva": fp.asignacion_nueva,
            "arrastre_confirmado": fp.arrastre_confirmado,
            "estado": fp.estado,
            "responsables": responsables.get(fondo.id, []),
        }
        for fp, fondo, comunidad, mp in session.execute(
            select(FondoPeriodo, Fondo, Comunidad.nombre, Microproyecto.codigo)
            .join(Fondo, Fondo.id == FondoPeriodo.fondo_id)
            .join(Comunidad, Comunidad.id == Fondo.comunidad_id)
            .outerjoin(Microproyecto, Microproyecto.id == Fondo.microproyecto_id)
            .where(FondoPeriodo.periodo_id == periodo.id)
            .order_by(Comunidad.nombre, Microproyecto.codigo.nulls_first())
        )
    ]
    return {
        "periodo": periodo.codigo,
        "estado_periodo": periodo.estado,
        "version": p.version,
        "estado": p.estado,
        "estado_financiero": p.estado_financiero,
        "aprobado_por": p.aprobado_por,
        "aprobado_en": p.aprobado_en,
        "cerrado_por": p.cerrado_por,
        "cerrado_en": p.cerrado_en,
        "cuota_total": p.cuota_total,
        "cupo_minimo": p.cupo_minimo,
        "capacidad_habitual": p.capacidad_habitual,
        "fase_habilitada": p.fase_habilitada,
        "parcialidades": [
            {"numero": v.numero, "fecha_limite": v.fecha_limite, "monto": v.monto,
             "version": v.version}
            for v in parcialidades_vigentes(session, periodo.id)
        ],
        "apertura_caja": (
            None if apertura is None else {
                "saldo_general_inicial": apertura.saldo_general_inicial,
                "referencia": apertura.referencia,
                "confirmado_en": apertura.confirmado_en,
            }
        ),
        "gastos_operativos": [
            {"id": g.id, "codigo": g.codigo, "concepto": g.concepto, "periodicidad": g.periodicidad,
             "costo_unitario": g.costo_unitario, "cantidad_semestre": g.cantidad_semestre,
             "activo": g.activo}
            for g in session.scalars(
                select(GastoOperativoConfig)
                .where(GastoOperativoConfig.periodo_id == periodo.id)
                .order_by(GastoOperativoConfig.codigo)
            )
        ],
        "fondos": fondos,
        "es_demo": es_base_demo(session),
    }


def actualizar_semestre(
    session: Session, codigo: str, *, version: int, cambios: dict[str, Any], usuario_id: int
) -> PresupuestoSemestral:
    """Cupo mínimo, capacidad habitual y FASE. No cambia la proyección de dinero."""
    presupuesto = bloquear_presupuesto(session, codigo)
    exigir_version(presupuesto, version)
    exigir_finanzas_abiertas(presupuesto)
    cambios = {k: v for k, v in cambios.items() if getattr(presupuesto, k) != v}
    if not cambios:
        return presupuesto
    if cambios.get("cupo_minimo", 1) < 1 or cambios.get("capacidad_habitual", 1) < 1:
        raise ReglaDeNegocioError("El cupo mínimo y la capacidad deben ser positivos")
    cupo = cambios.get("cupo_minimo", presupuesto.cupo_minimo)
    if cupo > cambios.get("capacidad_habitual", presupuesto.capacidad_habitual):
        raise ReglaDeNegocioError("El cupo mínimo no puede ser mayor que la capacidad")
    antes = {k: getattr(presupuesto, k) for k in cambios}
    for clave, valor in cambios.items():
        setattr(presupuesto, clave, valor)
    tocar(presupuesto, usuario_id)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="ACTUALIZAR_SEMESTRE",
        entidad="presupuestos_semestrales",
        entidad_id=presupuesto.id,
        antes=antes,
        despues=cambios,
    )
    return presupuesto


# --- Cuota y parcialidades -------------------------------------------------------------


def configurar_cuota(
    session: Session,
    codigo: str,
    cuota: Decimal,
    parcialidades: Sequence[tuple[date, Decimal]],
    *,
    version: int | None = None,
    motivo: str | None = None,
    usuario_id: int | None,
) -> Resultado:
    """Cambia la cuota ordinaria y sus parcialidades: montos, fechas y número.

    Una parcialidad que cambia no se edita: se marca como reemplazada y se crea otra.
    Las obligaciones ya generadas no cambian (siguen ligadas a su versión); si existen,
    o si el presupuesto está aprobado, el cambio necesita motivo. Aprobado, además,
    guarda una revisión con la línea base nueva. `version=None` solo desde el comando.
    """
    presupuesto = bloquear_presupuesto(session, codigo)
    if version is not None:
        exigir_version(presupuesto, version)
    exigir_finanzas_abiertas(presupuesto)
    motivo = _motivo_de_revision(presupuesto, motivo)
    obligaciones = session.scalar(
        select(func.count())
        .select_from(Obligacion)
        .where(Obligacion.periodo_id == presupuesto.periodo_id)
    )
    asignadas = session.scalar(
        select(func.count())
        .select_from(CuotaAsignada)
        .where(CuotaAsignada.periodo_id == presupuesto.periodo_id)
    )
    if asignadas and motivo is None:
        raise ReglaDeNegocioError(
            f"Ya hay {asignadas} cuotas asignadas en el semestre: indica el motivo del cambio. "
            "Las cuotas y obligaciones existentes no cambian; cada caso se corrige con un ajuste"
        )

    if cuota <= 0 or cuota != cuota.quantize(CENTAVO):
        raise ReglaDeNegocioError("La cuota debe ser positiva y con centavos como máximo")
    if not 1 <= len(parcialidades) <= MAX_PARCIALIDADES:
        raise ReglaDeNegocioError(f"Indica entre 1 y {MAX_PARCIALIDADES} parcialidades")
    if any(m <= 0 or m != m.quantize(CENTAVO) for _, m in parcialidades):
        raise ReglaDeNegocioError("Cada parcialidad debe ser positiva y con centavos como máximo")
    fechas = [f for f, _ in parcialidades]
    if any(a >= b for a, b in zip(fechas, fechas[1:], strict=False)):
        raise ReglaDeNegocioError("Las fechas de las parcialidades deben ser distintas y en orden")
    suma = sum((m for _, m in parcialidades), Decimal(0))
    if suma != cuota:
        raise ReglaDeNegocioError(f"Las parcialidades suman {suma}, no {cuota}")

    vigentes = {
        v.numero: v
        for v in session.scalars(
            select(VencimientoCuota)
            .where(
                VencimientoCuota.periodo_id == presupuesto.periodo_id,
                VencimientoCuota.reemplazado_en.is_(None),
            )
            .with_for_update()
        )
    }
    nuevas = {n: (f, m) for n, (f, m) in enumerate(parcialidades, start=1)}
    antes = {
        "cuota_total": presupuesto.cuota_total,
        "parcialidades": [
            {"numero": n, "fecha_limite": v.fecha_limite.isoformat(), "monto": v.monto}
            for n, v in sorted(vigentes.items())
        ],
    }
    despues = {
        "cuota_total": cuota,
        "parcialidades": [
            {"numero": n, "fecha_limite": f.isoformat(), "monto": m}
            for n, (f, m) in sorted(nuevas.items())
        ],
    }
    cambiadas = [
        n for n in sorted(set(vigentes) | set(nuevas))
        if n not in vigentes or n not in nuevas
        or (vigentes[n].fecha_limite, vigentes[n].monto) != nuevas[n]
    ]
    if presupuesto.cuota_total == cuota and not cambiadas:
        return Resultado(datos={"cambiadas": 0, "obligaciones_existentes": obligaciones})

    momento = ahora()
    # Primero se marcan las reemplazadas, para que las nuevas no choquen con los índices
    # únicos de número y fecha vigentes.
    for numero in cambiadas:
        if numero in vigentes:
            vigentes[numero].reemplazado_en = momento
            tocar(vigentes[numero], usuario_id, momento)
    session.flush()
    for numero in cambiadas:
        if numero in nuevas:
            fecha, monto = nuevas[numero]
            anterior = vigentes.get(numero)
            session.add(
                VencimientoCuota(
                    periodo_id=presupuesto.periodo_id,
                    numero=numero,
                    fecha_limite=fecha,
                    monto=monto,
                    version=anterior.version if anterior else 1,
                    creado_por=usuario_id,
                    actualizado_por=usuario_id,
                )
            )
    presupuesto.cuota_total = cuota
    presupuesto.num_parcialidades = len(parcialidades)
    tocar(presupuesto, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="CONFIGURAR_CUOTA",
        entidad="presupuestos_semestrales",
        entidad_id=presupuesto.id,
        antes=a_json(antes),
        despues=a_json({**despues, "motivo": motivo}),
    )
    resultado = Resultado(datos={"cambiadas": len(cambiadas), "obligaciones_existentes": obligaciones})
    if obligaciones:
        resultado.advertencias.append(
            f"Las {obligaciones} obligaciones ya generadas no cambian: cada diferencia "
            "se corrige con un ajuste"
        )
    if presupuesto.estado == EstadoPresupuesto.APROBADO:
        resultado.revision = registrar_revision(
            session, presupuesto, tipo="REVISION", motivo=motivo,
            cambios={"cuota": {"antes": antes, "despues": despues}}, usuario_id=usuario_id,
        )
    return resultado


# --- Aprobación, revisiones y cierre --------------------------------------------------


def _faltantes_para_aprobar(session: Session, presupuesto: PresupuestoSemestral) -> list[dict]:
    errores = []
    periodo_id = presupuesto.periodo_id
    vigentes = parcialidades_vigentes(session, periodo_id)
    if not vigentes:
        errores.append({"campo": "parcialidades", "detalle": "No hay parcialidades"})
    elif sum((v.monto for v in vigentes), Decimal(0)) != presupuesto.cuota_total:
        errores.append(
            {"campo": "parcialidades", "detalle": "Las parcialidades no suman la cuota"}
        )
    for linea in lineas_transporte(session, periodo_id):
        if linea.cantidad > 0 and linea.tarifa_vigente is None:
            errores.append({
                "campo": "tarifas",
                "detalle": f"{linea.comunidad} {linea.tipo_brigada.lower()} de "
                           f"{linea.plazas} plazas no tiene tarifa vigente",
            })
    con_fondo = set(
        session.execute(
            select(Fondo.comunidad_id, Fondo.microproyecto_id)
            .join(FondoPeriodo, FondoPeriodo.fondo_id == Fondo.id)
            .where(FondoPeriodo.periodo_id == periodo_id)
        ).all()
    )
    nombres = dict(session.execute(select(Comunidad.id, Comunidad.nombre)).all())
    codigos = dict(session.execute(select(Microproyecto.id, Microproyecto.codigo)).all())
    for comunidad_id in sorted(nombres):
        if (comunidad_id, None) not in con_fondo:
            errores.append({"campo": "fondos",
                            "detalle": f"Falta el fondo general de {nombres[comunidad_id]}"})
    for comunidad_id, mp_id in session.execute(
        select(ComunidadMicroproyecto.comunidad_id, ComunidadMicroproyecto.microproyecto_id)
        .where(ComunidadMicroproyecto.activo)
    ):
        if (comunidad_id, mp_id) not in con_fondo:
            errores.append({
                "campo": "fondos",
                "detalle": f"Falta el fondo de {codigos[mp_id]} en {nombres[comunidad_id]}",
            })
    return errores


def aprobar(session: Session, codigo: str, *, version: int, usuario_id: int) -> Resultado:
    presupuesto = bloquear_presupuesto(session, codigo)
    exigir_version(presupuesto, version)
    if presupuesto.estado == EstadoPresupuesto.APROBADO:
        raise ConflictoError("El presupuesto ya está aprobado")
    exigir_finanzas_abiertas(presupuesto)
    errores = _faltantes_para_aprobar(session, presupuesto)
    if errores:
        raise ValidacionError("Falta información para aprobar el presupuesto", errores)
    momento = ahora()
    presupuesto.estado = EstadoPresupuesto.APROBADO
    presupuesto.aprobado_por = usuario_id
    presupuesto.aprobado_en = momento
    tocar(presupuesto, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="APROBAR_PRESUPUESTO",
        entidad="presupuestos_semestrales",
        entidad_id=presupuesto.id,
        antes={"estado": EstadoPresupuesto.BORRADOR.value},
        despues={"estado": EstadoPresupuesto.APROBADO.value},
    )
    revision = registrar_revision(
        session, presupuesto, tipo="APROBACION", motivo=None, cambios=None, usuario_id=usuario_id
    )
    return Resultado(revision=revision)


def revisar(
    session: Session, codigo: str, *, version: int, motivo: str, usuario_id: int
) -> Resultado:
    """Revisión extraordinaria sin otro cambio: vuelve a fijar la línea base con la
    proyección actual (por ejemplo, después de reprogramar brigadas)."""
    presupuesto = bloquear_presupuesto(session, codigo)
    exigir_version(presupuesto, version)
    exigir_finanzas_abiertas(presupuesto)
    if presupuesto.estado != EstadoPresupuesto.APROBADO:
        raise ReglaDeNegocioError("Solo se revisa un presupuesto aprobado")
    motivo = _motivo_de_revision(presupuesto, motivo)
    anterior = ultima_revision(session, presupuesto.periodo_id)
    tocar(presupuesto, usuario_id)
    revision = registrar_revision(
        session, presupuesto, tipo="REVISION", motivo=motivo,
        cambios={"linea_base_anterior": anterior.numero if anterior else None},
        usuario_id=usuario_id,
    )
    return Resultado(revision=revision)


def listar_revisiones(session: Session, periodo_id: int) -> list[RevisionPresupuesto]:
    return list(
        session.scalars(
            select(RevisionPresupuesto)
            .where(RevisionPresupuesto.periodo_id == periodo_id)
            .order_by(RevisionPresupuesto.numero)
        )
    )


def _pendientes_para_cerrar(session: Session, periodo_id: int) -> list[dict]:
    errores = []
    reportes = session.scalar(
        select(func.count()).select_from(ReportePago).where(ReportePago.estado == "PENDIENTE")
    )
    if reportes:
        errores.append({"campo": "reportes_pago",
                        "detalle": f"{reportes} comprobantes de pago sin revisar"})
    reembolsos = session.execute(
        select(Reembolso.estado, func.count())
        .join(FondoPeriodo, FondoPeriodo.id == Reembolso.fondo_periodo_id)
        .where(FondoPeriodo.periodo_id == periodo_id,
               Reembolso.estado.in_(("PENDIENTE", "APROBADO")))
        .group_by(Reembolso.estado)
    ).all()
    for estado, n in reembolsos:
        detalle = "sin revisar" if estado == "PENDIENTE" else "aprobados sin pagar"
        errores.append({"campo": "reembolsos", "detalle": f"{n} reembolsos {detalle}"})
    pagadas = (
        select(AsignacionGasto.salida_brigada_id)
        .join(Gasto, Gasto.id == AsignacionGasto.gasto_id)
        .where(Gasto.anulado_en.is_(None), AsignacionGasto.salida_brigada_id.isnot(None))
    )
    salidas = session.execute(
        select(SalidaBrigada.estado, func.count())
        .join(Actividad, Actividad.id == SalidaBrigada.actividad_id)
        .where(
            Actividad.periodo_id == periodo_id,
            (SalidaBrigada.estado == "PROGRAMADA")
            | (
                (SalidaBrigada.estado == "REALIZADA")
                & (SalidaBrigada.costo_real > 0)
                & SalidaBrigada.id.not_in(pagadas)
            ),
        )
        .group_by(SalidaBrigada.estado)
    ).all()
    for estado, n in salidas:
        detalle = "todavía programadas" if estado == "PROGRAMADA" else "realizadas sin pagar"
        errores.append({"campo": "salidas", "detalle": f"{n} salidas {detalle}"})
    return errores


def cerrar_financiero(
    session: Session, codigo: str, *, version: int, motivo: str, usuario_id: int
) -> Resultado:
    """Cierre financiero. Los adeudos no lo impiden: se siguen cobrando después."""
    presupuesto = bloquear_presupuesto(session, codigo)
    exigir_version(presupuesto, version)
    if presupuesto.estado_financiero == EstadoFinanciero.CERRADO:
        raise ConflictoError("El semestre ya tiene cierre financiero")
    if presupuesto.estado != EstadoPresupuesto.APROBADO:
        raise ReglaDeNegocioError("Aprueba el presupuesto antes del cierre financiero")
    if not (motivo or "").strip():
        raise ReglaDeNegocioError("El cierre necesita un motivo o nota")
    errores = _pendientes_para_cerrar(session, presupuesto.periodo_id)
    if errores:
        raise ValidacionError("Hay pendientes que impiden el cierre financiero", errores)
    momento = ahora()
    presupuesto.estado_financiero = EstadoFinanciero.CERRADO
    presupuesto.cerrado_por = usuario_id
    presupuesto.cerrado_en = momento
    tocar(presupuesto, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="CERRAR_FINANZAS",
        entidad="presupuestos_semestrales",
        entidad_id=presupuesto.id,
        antes={"estado_financiero": EstadoFinanciero.ABIERTO.value},
        despues={"estado_financiero": EstadoFinanciero.CERRADO.value, "motivo": motivo},
    )
    revision = registrar_revision(
        session, presupuesto, tipo="CIERRE", motivo=motivo.strip(), cambios=None,
        usuario_id=usuario_id,
    )
    return Resultado(revision=revision)


# --- Tarifas ------------------------------------------------------------------------


def listar_tarifas(session: Session, periodo_id: int, *, historial: bool) -> list[dict]:
    consulta = (
        select(TarifaTransporte, Comunidad.nombre)
        .join(Comunidad, Comunidad.id == TarifaTransporte.comunidad_id)
        .where(TarifaTransporte.periodo_id == periodo_id)
        .order_by(Comunidad.nombre, TarifaTransporte.tipo_brigada, TarifaTransporte.plazas,
                  TarifaTransporte.version)
    )
    if not historial:
        consulta = consulta.where(TarifaTransporte.reemplazada_en.is_(None))
    return [
        {"id": t.id, "comunidad_id": t.comunidad_id, "comunidad": nombre,
         "tipo_brigada": t.tipo_brigada, "plazas": t.plazas, "monto": t.monto,
         "incluye_iva": t.incluye_iva, "version": t.version, "reemplazada_en": t.reemplazada_en}
        for t, nombre in session.execute(consulta)
    ]


def _validar_combinacion(session: Session, comunidad_id: int, tipo: str, plazas: int) -> None:
    if session.get(Comunidad, comunidad_id) is None:
        raise NoEncontradoError("No existe esa comunidad")
    if tipo not in TipoBrigada.__members__:
        raise ReglaDeNegocioError("El tipo de brigada es SIMPLE o DOBLE")
    if not 1 <= plazas <= 60:
        raise ReglaDeNegocioError("Las plazas van de 1 a 60")


def fijar_tarifa(
    session: Session,
    codigo: str,
    comunidad_id: int,
    tipo: str,
    plazas: int,
    *,
    version: int | None,
    monto: Decimal,
    incluye_iva: bool,
    motivo: str | None,
    usuario_id: int,
) -> Resultado:
    """Crea o reemplaza una tarifa (nunca la edita).

    La tarifa nueva se aplica solo a las salidas PROGRAMADAS sin precio confirmado. Las
    que tienen precio confirmado conservan su costo, salvo que Mesa lo cambie en la
    salida; las realizadas y canceladas nunca cambian."""
    presupuesto = bloquear_presupuesto(session, codigo)
    exigir_finanzas_abiertas(presupuesto)
    _validar_combinacion(session, comunidad_id, tipo, plazas)
    if monto <= 0:
        raise ReglaDeNegocioError("La tarifa debe ser positiva")
    motivo = _motivo_de_revision(presupuesto, motivo)
    periodo_id = presupuesto.periodo_id
    vigente = session.scalar(
        select(TarifaTransporte)
        .where(
            TarifaTransporte.periodo_id == periodo_id,
            TarifaTransporte.comunidad_id == comunidad_id,
            TarifaTransporte.tipo_brigada == tipo,
            TarifaTransporte.plazas == plazas,
            TarifaTransporte.reemplazada_en.is_(None),
        )
        .with_for_update()
    )
    if vigente is not None:
        exigir_version(vigente, version)
        if vigente.monto == monto and vigente.incluye_iva == incluye_iva:
            return Resultado(datos={"tarifa": vigente, "salidas_actualizadas": [],
                                    "salidas_con_precio_confirmado": []})
    momento = ahora()
    if vigente is not None:
        vigente.reemplazada_en = momento
        vigente.actualizado_por = usuario_id
        vigente.actualizado_en = momento
        session.flush()
    nueva = TarifaTransporte(
        periodo_id=periodo_id, comunidad_id=comunidad_id, tipo_brigada=tipo, plazas=plazas,
        monto=monto, incluye_iva=incluye_iva,
        version=vigente.version + 1 if vigente else 1,
        creado_por=usuario_id, actualizado_por=usuario_id,
    )
    session.add(nueva)
    session.flush()

    programadas = list(
        session.scalars(
            select(SalidaBrigada)
            .join(Actividad, Actividad.id == SalidaBrigada.actividad_id)
            .where(
                Actividad.periodo_id == periodo_id,
                SalidaBrigada.comunidad_id == comunidad_id,
                SalidaBrigada.tipo_brigada == tipo,
                SalidaBrigada.plazas == plazas,
                SalidaBrigada.estado == "PROGRAMADA",
            )
            .with_for_update(of=SalidaBrigada)
        )
    )
    actualizadas, confirmadas = [], []
    for salida in programadas:
        if salida.precio_confirmado_en is not None:
            confirmadas.append(salida.id)
            continue
        salida.tarifa_id = nueva.id
        salida.costo_previsto = monto
        tocar(salida, usuario_id, momento)
        actualizadas.append(salida.id)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="FIJAR_TARIFA",
        entidad="tarifas_transporte",
        entidad_id=nueva.id,
        antes=None if vigente is None else a_json(
            {"id": vigente.id, "monto": vigente.monto, "incluye_iva": vigente.incluye_iva}
        ),
        despues=a_json({"monto": monto, "incluye_iva": incluye_iva, "motivo": motivo,
                        "salidas_actualizadas": actualizadas}),
    )
    resultado = Resultado(datos={"tarifa": nueva, "salidas_actualizadas": actualizadas,
                                 "salidas_con_precio_confirmado": confirmadas})
    if confirmadas:
        resultado.advertencias.append(
            f"{len(confirmadas)} salidas con precio confirmado conservan su costo; "
            "cámbialo en cada salida si el proveedor lo acepta"
        )
    if presupuesto.estado == EstadoPresupuesto.APROBADO:
        tocar(presupuesto, usuario_id, momento)
        resultado.revision = registrar_revision(
            session, presupuesto, tipo="REVISION", motivo=motivo,
            cambios={"tarifa": {
                "comunidad_id": comunidad_id, "tipo_brigada": tipo, "plazas": plazas,
                "antes": vigente.monto if vigente else None, "despues": monto,
            }},
            usuario_id=usuario_id,
        )
    return resultado


# --- Plan de transporte -------------------------------------------------------------


def fijar_plan(
    session: Session,
    codigo: str,
    comunidad_id: int,
    tipo: str,
    plazas: int,
    *,
    version: int | None,
    cantidad: int,
    motivo: str | None,
    usuario_id: int,
) -> Resultado:
    presupuesto = bloquear_presupuesto(session, codigo)
    exigir_finanzas_abiertas(presupuesto)
    _validar_combinacion(session, comunidad_id, tipo, plazas)
    if not 0 <= cantidad <= MAX_CANTIDAD_PLAN:
        raise ReglaDeNegocioError(f"La cantidad va de 0 a {MAX_CANTIDAD_PLAN}")
    motivo = _motivo_de_revision(presupuesto, motivo)
    periodo_id = presupuesto.periodo_id
    plan = session.scalar(
        select(PlanTransporte)
        .where(
            PlanTransporte.periodo_id == periodo_id,
            PlanTransporte.comunidad_id == comunidad_id,
            PlanTransporte.tipo_brigada == tipo,
            PlanTransporte.plazas == plazas,
        )
        .with_for_update()
    )
    linea = next(
        (x for x in lineas_transporte(session, periodo_id)
         if (x.comunidad_id, x.tipo_brigada, x.plazas) == (comunidad_id, tipo, plazas)),
        None,
    )
    if plan is not None:
        exigir_version(plan, version)
        if plan.cantidad == cantidad:
            return Resultado(datos={"plan": plan})
    elif cantidad > 0 and (linea is None or linea.tarifa_vigente is None):
        raise ReglaDeNegocioError("Esa comunidad, tipo y plazas no tiene tarifa vigente")

    antes = plan.cantidad if plan else None
    momento = ahora()
    if plan is None:
        plan = PlanTransporte(
            periodo_id=periodo_id, comunidad_id=comunidad_id, tipo_brigada=tipo,
            plazas=plazas, cantidad=cantidad, creado_por=usuario_id, actualizado_por=usuario_id,
        )
        session.add(plan)
    else:
        plan.cantidad = cantidad
        tocar(plan, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="FIJAR_PLAN_TRANSPORTE",
        entidad="plan_transporte",
        entidad_id=plan.id,
        antes=None if antes is None else {"cantidad": antes},
        despues={"cantidad": cantidad, "motivo": motivo},
    )
    resultado = Resultado(datos={"plan": plan})
    usadas = (linea.programadas + linea.realizadas) if linea else 0
    if cantidad < usadas:
        resultado.advertencias.append(
            f"Ya hay {usadas} salidas programadas o realizadas, más que las {cantidad} planeadas"
        )
    if presupuesto.estado == EstadoPresupuesto.APROBADO:
        tocar(presupuesto, usuario_id, momento)
        resultado.revision = registrar_revision(
            session, presupuesto, tipo="REVISION", motivo=motivo,
            cambios={"plan": {"comunidad_id": comunidad_id, "tipo_brigada": tipo,
                              "plazas": plazas, "antes": antes, "despues": cantidad}},
            usuario_id=usuario_id,
        )
    return resultado


# --- Supuestos de la demo -----------------------------------------------------------


def listar_supuestos(session: Session, periodo_id: int) -> list[SupuestoProyeccion]:
    return list(
        session.scalars(
            select(SupuestoProyeccion)
            .where(SupuestoProyeccion.periodo_id == periodo_id)
            .order_by(SupuestoProyeccion.codigo)
        )
    )


def actualizar_supuesto(
    session: Session,
    codigo: str,
    supuesto: str,
    *,
    version: int,
    monto: Decimal | None,
    activo: bool | None,
    usuario_id: int,
) -> SupuestoProyeccion:
    """Solo en la demo. Un supuesto no crea dinero: solo cambia la proyección."""
    if not es_base_demo(session):
        raise ReglaDeNegocioError("Los supuestos simulados solo existen en la demo")
    presupuesto = bloquear_presupuesto(session, codigo)
    exigir_finanzas_abiertas(presupuesto)
    fila = session.scalar(
        select(SupuestoProyeccion)
        .where(SupuestoProyeccion.periodo_id == presupuesto.periodo_id,
               SupuestoProyeccion.codigo == supuesto)
        .with_for_update()
    )
    if fila is None:
        raise NoEncontradoError("No existe ese supuesto")
    exigir_version(fila, version)
    cambios = {k: v for k, v in (("monto", monto), ("activo", activo))
               if v is not None and getattr(fila, k) != v}
    if not cambios:
        return fila
    if cambios.get("monto", 0) < 0:
        raise ReglaDeNegocioError("El monto no puede ser negativo")
    antes = {k: getattr(fila, k) for k in cambios}
    for clave, valor in cambios.items():
        setattr(fila, clave, valor)
    tocar(fila, usuario_id)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="ACTUALIZAR_SUPUESTO_DEMO",
        entidad="supuestos_proyeccion",
        entidad_id=fila.id,
        antes=a_json(antes),
        despues=a_json(cambios),
    )
    return fila

