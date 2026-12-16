"""Proyección financiera de un semestre, calculada en cada consulta (nunca se guarda,
salvo como línea base de una revisión).

Mantiene separados:
- ingresos proyectados: cuotas de activos, rifas sin cumplimiento histórico y supuestos
  simulados de la demo;
- ingresos recibidos: pagos aplicados a obligaciones del semestre (históricos o de caja) y
  otros ingresos registrados;
- caja real: movimientos de caja, con la apertura por confirmar mientras no exista;
- comprometido y disponible (sin apertura, el disponible es desconocido, no cero).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Actividad,
    AperturaCaja,
    AplicacionPago,
    AsignacionFondo,
    AsignacionGasto,
    Comunidad,
    CuotaAsignada,
    FondoPeriodo,
    Gasto,
    GastoOperativoConfig,
    Ingreso,
    Integrante,
    IntegrantePeriodo,
    MovimientoCaja,
    Obligacion,
    Pago,
    Periodo,
    PlanTransporte,
    PresupuestoSemestral,
    Reembolso,
    RevisionPresupuesto,
    Rifa,
    RifaParticipacion,
    SalidaBrigada,
    SupuestoProyeccion,
    TarifaTransporte,
    VencimientoCuota,
)
from app.services.errores import NoEncontradoError

CENTAVO = Decimal("0.01")
CERO = Decimal("0.00")


def dinero(valor: Any) -> Decimal:
    return Decimal(valor or 0).quantize(CENTAVO)


def a_json(valor: Any) -> Any:
    """Convierte Decimal a texto y las fechas a ISO (línea base en JSONB y respuestas)."""
    if isinstance(valor, Decimal):
        return str(valor.quantize(CENTAVO))
    if isinstance(valor, dict):
        return {k: a_json(v) for k, v in valor.items()}
    if isinstance(valor, list | tuple):
        return [a_json(v) for v in valor]
    if isinstance(valor, datetime | date):
        return valor.isoformat()
    return valor


def presupuesto_de(session: Session, periodo_id: int) -> PresupuestoSemestral:
    presupuesto = session.scalar(
        select(PresupuestoSemestral).where(PresupuestoSemestral.periodo_id == periodo_id)
    )
    if presupuesto is None:
        raise NoEncontradoError("El semestre no tiene presupuesto")
    return presupuesto


def proyeccion_cuotas(session: Session, periodo_id: int) -> dict[str, Any]:
    """Ingreso esperado por cuotas. Solo cuenta a los integrantes activos.

    Si ya hay cuotas asignadas, se suman las de los activos; si no, activos × cuota.
    """
    presupuesto = presupuesto_de(session, periodo_id)
    activos = session.scalar(
        select(func.count())
        .select_from(IntegrantePeriodo)
        .join(Integrante, Integrante.id == IntegrantePeriodo.integrante_id)
        .where(IntegrantePeriodo.periodo_id == periodo_id, Integrante.activo)
    )
    asignadas = session.execute(
        select(Integrante.activo, func.count(), func.coalesce(func.sum(CuotaAsignada.monto), 0))
        .join(Integrante, Integrante.id == CuotaAsignada.integrante_id)
        .where(CuotaAsignada.periodo_id == periodo_id)
        .group_by(Integrante.activo)
    ).all()
    por_estado = {activo: (n, Decimal(total)) for activo, n, total in asignadas}
    rifas = session.scalar(
        select(func.coalesce(func.sum(Rifa.boletos_por_integrante * Rifa.precio_boleto), 0))
        .where(Rifa.periodo_id == periodo_id, Rifa.estado != "CANCELADA")
    )
    if por_estado:
        fuente = "CUOTAS_ASIGNADAS"
        esperado = por_estado.get(True, (0, Decimal(0)))[1]
    else:
        fuente = "CUOTA_ORDINARIA"
        esperado = presupuesto.cuota_total * activos
    return {
        "fuente": fuente,
        "cuota_ordinaria": presupuesto.cuota_total,
        "integrantes_activos": activos,
        "cuotas_de_inactivos_excluidas": por_estado.get(False, (0, Decimal(0)))[0],
        "ingreso_esperado_cuotas": dinero(esperado),
        "ingreso_objetivo_por_integrante": presupuesto.cuota_total + Decimal(rifas),
    }


@dataclass
class LineaTransporte:
    comunidad_id: int
    comunidad: str
    tipo_brigada: str
    plazas: int
    cantidad: int
    version: int | None
    programadas: int = 0
    realizadas: int = 0
    canceladas: int = 0
    costo_programadas: Decimal = CERO
    costo_realizadas: Decimal = CERO
    tarifa_id: int | None = None
    tarifa_vigente: Decimal | None = None

    @property
    def por_programar(self) -> int:
        return max(0, self.cantidad - self.realizadas - self.programadas - self.canceladas)

    @property
    def proyectado(self) -> Decimal:
        pendiente = (self.tarifa_vigente or CERO) * self.por_programar
        return dinero(self.costo_realizadas + self.costo_programadas + pendiente)

    def como_dict(self) -> dict[str, Any]:
        return {
            "comunidad_id": self.comunidad_id,
            "comunidad": self.comunidad,
            "tipo_brigada": self.tipo_brigada,
            "plazas": self.plazas,
            "cantidad": self.cantidad,
            "version": self.version,
            "programadas": self.programadas,
            "realizadas": self.realizadas,
            "canceladas": self.canceladas,
            "por_programar": self.por_programar,
            "tarifa_id": self.tarifa_id,
            "tarifa_vigente": self.tarifa_vigente,
            "costo_proyectado": self.proyectado,
        }


def lineas_transporte(session: Session, periodo_id: int) -> list[LineaTransporte]:
    """Por cada línea del plan: realizadas (costo real) + programadas (costo previsto) +
    las que faltan por programar × tarifa vigente. Las canceladas ocupan su lugar en el
    plan y no cuestan. Una combinación con salidas pero sin plan aparece con cantidad 0."""
    nombres = dict(session.execute(select(Comunidad.id, Comunidad.nombre)).all())
    lineas: dict[tuple[int, str, int], LineaTransporte] = {}

    def linea(comunidad_id: int, tipo: str, plazas: int) -> LineaTransporte:
        clave = (comunidad_id, tipo, plazas)
        if clave not in lineas:
            lineas[clave] = LineaTransporte(
                comunidad_id, nombres.get(comunidad_id, ""), tipo, plazas, 0, None
            )
        return lineas[clave]

    for plan in session.scalars(
        select(PlanTransporte).where(PlanTransporte.periodo_id == periodo_id)
    ):
        nueva = linea(plan.comunidad_id, plan.tipo_brigada, plan.plazas)
        nueva.cantidad = plan.cantidad
        nueva.version = plan.version

    salidas = session.execute(
        select(
            SalidaBrigada.comunidad_id,
            SalidaBrigada.tipo_brigada,
            SalidaBrigada.plazas,
            SalidaBrigada.estado,
            func.count(),
            func.sum(func.coalesce(SalidaBrigada.costo_real, SalidaBrigada.costo_previsto)),
        )
        .join(Actividad, Actividad.id == SalidaBrigada.actividad_id)
        .where(Actividad.periodo_id == periodo_id)
        .group_by(
            SalidaBrigada.comunidad_id,
            SalidaBrigada.tipo_brigada,
            SalidaBrigada.plazas,
            SalidaBrigada.estado,
        )
    ).all()
    for comunidad_id, tipo, plazas, estado, n, costo in salidas:
        actual = linea(comunidad_id, tipo, plazas)
        if estado == "REALIZADA":
            actual.realizadas, actual.costo_realizadas = n, dinero(costo)
        elif estado == "PROGRAMADA":
            actual.programadas, actual.costo_programadas = n, dinero(costo)
        else:
            actual.canceladas = n

    for tarifa in session.scalars(
        select(TarifaTransporte).where(
            TarifaTransporte.periodo_id == periodo_id, TarifaTransporte.reemplazada_en.is_(None)
        )
    ):
        clave = (tarifa.comunidad_id, tarifa.tipo_brigada, tarifa.plazas)
        if clave in lineas:
            lineas[clave].tarifa_id = tarifa.id
            lineas[clave].tarifa_vigente = tarifa.monto
    return sorted(lineas.values(), key=lambda x: (x.comunidad, x.tipo_brigada, x.plazas))


def _rifas(session: Session, periodo_id: int, activos: int) -> dict[str, Any]:
    """Proyectado: la meta si existe; si no, boletos × precio por cada participación sin
    cumplimiento histórico. Sin participaciones todavía, por cada integrante activo. Un
    cumplimiento histórico (O26) no se convierte en ingreso esperado."""
    participaciones = dict(
        session.execute(
            select(
                RifaParticipacion.rifa_id,
                func.count().filter(RifaParticipacion.cumplimiento_historico.is_(False)),
            )
            .join(Rifa, Rifa.id == RifaParticipacion.rifa_id)
            .where(Rifa.periodo_id == periodo_id)
            .group_by(RifaParticipacion.rifa_id)
        ).all()
    )
    historicas = session.scalar(
        select(func.count())
        .select_from(RifaParticipacion)
        .join(Rifa, Rifa.id == RifaParticipacion.rifa_id)
        .where(Rifa.periodo_id == periodo_id, RifaParticipacion.cumplimiento_historico)
    )
    detalle = []
    total = CERO
    for rifa in session.scalars(
        select(Rifa)
        .where(Rifa.periodo_id == periodo_id, Rifa.estado != "CANCELADA")
        .order_by(Rifa.codigo)
    ):
        por_persona = rifa.boletos_por_integrante * rifa.precio_boleto
        if rifa.meta_recaudacion is not None:
            proyectado, base = rifa.meta_recaudacion, "META"
        elif rifa.id in participaciones:
            proyectado, base = por_persona * participaciones[rifa.id], "PARTICIPACIONES"
        else:
            proyectado, base = por_persona * activos, "INTEGRANTES_ACTIVOS"
        total += proyectado
        detalle.append(
            {"codigo": rifa.codigo, "nombre": rifa.nombre, "base": base,
             "proyectado": dinero(proyectado)}
        )
    return {"proyectado": dinero(total), "cumplimiento_historico": historicas, "rifas": detalle}


def _recibido(session: Session, periodo_id: int) -> dict[str, Any]:
    aplicado = dict(
        session.execute(
            select(Pago.origen, func.sum(AplicacionPago.monto))
            .join(Pago, Pago.id == AplicacionPago.pago_id)
            .join(Obligacion, Obligacion.id == AplicacionPago.obligacion_id)
            .where(Obligacion.periodo_id == periodo_id, AplicacionPago.anulado_en.is_(None))
            .group_by(Pago.origen)
        ).all()
    )
    otros = dict(
        session.execute(
            select(Ingreso.tipo, func.sum(Ingreso.monto))
            .where(Ingreso.periodo_id == periodo_id, Ingreso.anulado_en.is_(None))
            .group_by(Ingreso.tipo)
        ).all()
    )
    resultado = {
        "cuotas_historicas": dinero(aplicado.get("HISTORICO")),
        "cuotas_caja": dinero(aplicado.get("CAJA")),
        "rifas": dinero(otros.get("RIFA")),
        "donativos": dinero(otros.get("DONATIVO")),
        "ventas_eventos": dinero(otros.get("VENTA_EVENTO")),
        "otros": dinero(otros.get("OTRO")),
    }
    resultado["total"] = dinero(sum(resultado.values(), CERO))
    return resultado


def _caja(session: Session, periodo_id: int, comprometido: Decimal) -> dict[str, Any]:
    """Entradas y salidas reales de caja. Un reverso resta lo que su original sumó; las
    entregas y devoluciones entre la caja central y las custodias no cambian el total."""
    totales: dict[str, Decimal] = defaultdict(lambda: CERO)
    for tipo, es_reverso, monto in session.execute(
        select(MovimientoCaja.tipo, MovimientoCaja.revierte_id.isnot(None), func.sum(MovimientoCaja.monto))
        .where(MovimientoCaja.periodo_id == periodo_id)
        .group_by(MovimientoCaja.tipo, MovimientoCaja.revierte_id.isnot(None))
    ):
        totales[tipo] += -monto if es_reverso else monto
    entradas, salidas = dinero(totales["INGRESO"]), dinero(totales["EGRESO"])
    apertura = session.scalar(select(AperturaCaja).where(AperturaCaja.periodo_id == periodo_id))
    saldo_inicial = apertura.saldo_general_inicial if apertura else None
    return {
        "estado": "CONFIRMADA" if apertura else "POR_CONFIRMAR",
        "apertura": saldo_inicial,
        "entradas": entradas,
        "salidas": salidas,
        "movimientos_netos": entradas - salidas,
        "disponible": (
            None if apertura is None else dinero(saldo_inicial + entradas - salidas - comprometido)
        ),
    }


def proyectar(session: Session, periodo_id: int) -> dict[str, Any]:
    presupuesto = presupuesto_de(session, periodo_id)
    codigo = session.scalar(select(Periodo.codigo).where(Periodo.id == periodo_id))
    advertencias: list[str] = []

    cuotas = proyeccion_cuotas(session, periodo_id)
    rifas = _rifas(session, periodo_id, cuotas["integrantes_activos"])
    supuestos = [
        {"codigo": s.codigo, "nombre": s.nombre, "descripcion": s.descripcion,
         "monto": dinero(s.monto), "simulado": s.simulado}
        for s in session.scalars(
            select(SupuestoProyeccion)
            .where(SupuestoProyeccion.periodo_id == periodo_id, SupuestoProyeccion.activo)
            .order_by(SupuestoProyeccion.codigo)
        )
    ]
    total_supuestos = dinero(sum((s["monto"] for s in supuestos), CERO))
    if supuestos:
        advertencias.append(
            "Incluye supuestos simulados de la demo: no son dinero recibido ni comprometido"
        )
    ingresos_total = dinero(cuotas["ingreso_esperado_cuotas"] + rifas["proyectado"] + total_supuestos)

    lineas = lineas_transporte(session, periodo_id)
    for linea in lineas:
        if linea.por_programar and linea.tarifa_vigente is None:
            advertencias.append(
                f"{linea.comunidad} {linea.tipo_brigada.lower()} de {linea.plazas} plazas no "
                "tiene tarifa vigente; sus salidas por programar no se cuentan"
            )
    pagado = session.scalar(
        select(func.coalesce(func.sum(AsignacionGasto.monto), 0))
        .join(Gasto, Gasto.id == AsignacionGasto.gasto_id)
        .join(SalidaBrigada, SalidaBrigada.id == AsignacionGasto.salida_brigada_id)
        .join(Actividad, Actividad.id == SalidaBrigada.actividad_id)
        .where(Actividad.periodo_id == periodo_id, Gasto.anulado_en.is_(None))
    )
    transporte = {
        "proyectado": dinero(sum((x.proyectado for x in lineas), CERO)),
        "programado": dinero(sum((x.costo_programadas for x in lineas), CERO)),
        "realizado": dinero(sum((x.costo_realizadas for x in lineas), CERO)),
        "pagado": dinero(pagado),
        "salidas_canceladas": sum(x.canceladas for x in lineas),
        "por_linea": [x.como_dict() for x in lineas],
    }
    operativos = session.scalar(
        select(
            func.coalesce(
                func.sum(GastoOperativoConfig.costo_unitario * GastoOperativoConfig.cantidad_semestre),
                0,
            )
        ).where(GastoOperativoConfig.periodo_id == periodo_id, GastoOperativoConfig.activo)
    )
    fondos = session.scalar(
        select(func.coalesce(func.sum(FondoPeriodo.asignacion_nueva), 0)).where(
            FondoPeriodo.periodo_id == periodo_id
        )
    )
    adicionales = session.scalar(
        select(func.coalesce(func.sum(AsignacionFondo.monto), 0))
        .join(FondoPeriodo, FondoPeriodo.id == AsignacionFondo.fondo_periodo_id)
        .where(FondoPeriodo.periodo_id == periodo_id)
    )
    egresos_total = dinero(transporte["proyectado"] + dinero(operativos) + dinero(fondos))

    comprometido = dinero(
        session.scalar(
            select(func.coalesce(func.sum(Reembolso.monto), 0))
            .join(FondoPeriodo, FondoPeriodo.id == Reembolso.fondo_periodo_id)
            .where(FondoPeriodo.periodo_id == periodo_id, Reembolso.estado == "APROBADO")
        )
    )
    proyeccion = {
        "periodo": codigo,
        "calculado_en": datetime.now(UTC),
        "estado": presupuesto.estado,
        "estado_financiero": presupuesto.estado_financiero,
        "cuota_total": presupuesto.cuota_total,
        "parcialidades": [
            {"numero": v.numero, "fecha_limite": v.fecha_limite.isoformat(), "monto": v.monto}
            for v in parcialidades_vigentes(session, periodo_id)
        ],
        "ingresos_proyectados": {
            "cuotas": {
                "proyectado": cuotas["ingreso_esperado_cuotas"],
                "fuente": cuotas["fuente"],
                "integrantes_activos": cuotas["integrantes_activos"],
                "cuotas_de_inactivos_excluidas": cuotas["cuotas_de_inactivos_excluidas"],
            },
            "rifas": rifas,
            "supuestos": supuestos,
            "total_supuestos": total_supuestos,
            "total": ingresos_total,
        },
        "ingresos_recibidos": _recibido(session, periodo_id),
        "egresos_proyectados": {
            "transporte": transporte,
            "gastos_operativos": dinero(operativos),
            "fondos": dinero(fondos),
            "asignaciones_adicionales_fondos": dinero(adicionales),
            "total": egresos_total,
        },
        "resultado_proyectado": dinero(ingresos_total - egresos_total),
        "comprometido": comprometido,
        "caja": _caja(session, periodo_id, comprometido),
        "advertencias": advertencias,
    }
    proyeccion["linea_base"] = comparar_con_linea_base(session, periodo_id, proyeccion)
    return proyeccion


def parcialidades_vigentes(session: Session, periodo_id: int) -> list[VencimientoCuota]:
    return list(
        session.scalars(
            select(VencimientoCuota)
            .where(
                VencimientoCuota.periodo_id == periodo_id,
                VencimientoCuota.reemplazado_en.is_(None),
            )
            .order_by(VencimientoCuota.numero)
        )
    )


# Cifras que se guardan en la línea base y se comparan contra la proyección vigente.
COMPARABLES = {
    "ingresos_cuotas": ("ingresos_proyectados", "cuotas", "proyectado"),
    "ingresos_rifas": ("ingresos_proyectados", "rifas", "proyectado"),
    "ingresos_supuestos": ("ingresos_proyectados", "total_supuestos"),
    "ingresos_total": ("ingresos_proyectados", "total"),
    "egresos_transporte": ("egresos_proyectados", "transporte", "proyectado"),
    "egresos_gastos_operativos": ("egresos_proyectados", "gastos_operativos"),
    "egresos_fondos": ("egresos_proyectados", "fondos"),
    "egresos_total": ("egresos_proyectados", "total"),
    "resultado_proyectado": ("resultado_proyectado",),
}


def _valor(proyeccion: dict[str, Any], ruta: tuple[str, ...]) -> Decimal:
    actual: Any = proyeccion
    for parte in ruta:
        actual = actual[parte]
    return Decimal(actual)


def linea_base(proyeccion: dict[str, Any]) -> dict[str, Any]:
    """Lo que se guarda al aprobar, revisar o cerrar: cifras, configuración y transporte."""
    return a_json(
        {
            "calculado_en": proyeccion["calculado_en"],
            "cuota_total": proyeccion["cuota_total"],
            "parcialidades": proyeccion["parcialidades"],
            "cifras": {k: _valor(proyeccion, r) for k, r in COMPARABLES.items()},
            "supuestos": proyeccion["ingresos_proyectados"]["supuestos"],
            "transporte": [
                {k: x[k] for k in ("comunidad_id", "tipo_brigada", "plazas", "cantidad",
                                   "tarifa_vigente", "costo_proyectado")}
                for x in proyeccion["egresos_proyectados"]["transporte"]["por_linea"]
            ],
        }
    )


def ultima_revision(session: Session, periodo_id: int) -> RevisionPresupuesto | None:
    return session.scalar(
        select(RevisionPresupuesto)
        .where(RevisionPresupuesto.periodo_id == periodo_id)
        .order_by(RevisionPresupuesto.numero.desc())
        .limit(1)
    )


def comparar_con_linea_base(
    session: Session, periodo_id: int, proyeccion: dict[str, Any]
) -> dict[str, Any] | None:
    revision = ultima_revision(session, periodo_id)
    if revision is None:
        return None
    base = revision.linea_base.get("cifras", {})
    diferencias = defaultdict(dict)
    for clave, ruta in COMPARABLES.items():
        if clave not in base:
            continue
        vigente = _valor(proyeccion, ruta)
        aprobado = Decimal(base[clave])
        diferencias[clave] = {
            "linea_base": dinero(aprobado),
            "vigente": dinero(vigente),
            "diferencia": dinero(vigente - aprobado),
        }
    return {
        "revision": revision.numero,
        "tipo": revision.tipo,
        "motivo": revision.motivo,
        "creada_en": revision.creado_en,
        "cifras": dict(diferencias),
    }
