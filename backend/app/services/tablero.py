"""Tablero de Mesa, pendientes de revisión y simulación de la planeación.

La simulación aplica los cambios dentro de una transacción anidada, calcula la proyección
con las mismas reglas que la real y la deshace: nada se guarda ni se audita. Para guardar
un cambio se usan los endpoints de planeación (que piden versión y, si el presupuesto ya
está aprobado, motivo).
"""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    FondoPeriodo,
    Gasto,
    MovimientoCaja,
    PlanTransporte,
    Reembolso,
    ReportePago,
    SaldoHistorico,
    SupuestoProyeccion,
    TarifaTransporte,
)
from app.services import brigadas
from app.services.cobranza import cobranza_por_vencimiento, resumen_cuotas
from app.services.errores import ReglaDeNegocioError
from app.services.fondos import listar_fondos
from app.services.presupuesto import periodo_por_codigo
from app.services.proyeccion import CERO, dinero, presupuesto_de, proyectar
from app.services.recaudacion import resumen_recaudacion


def pendientes(session: Session, codigo: str) -> dict[str, Any]:
    """Lo que espera una decisión de Mesa."""
    periodo = periodo_por_codigo(session, codigo)
    reembolsos = dict(
        session.execute(
            select(Reembolso.estado, func.count())
            .join(FondoPeriodo, FondoPeriodo.id == Reembolso.fondo_periodo_id)
            .where(FondoPeriodo.periodo_id == periodo.id, Reembolso.estado.in_(("PENDIENTE", "APROBADO")))
            .group_by(Reembolso.estado)
        ).all()
    )
    por_pagar = brigadas.por_pagar(session, periodo.id, hasta=None)
    return {
        "comprobantes_pago": session.scalar(
            select(func.count()).select_from(ReportePago).where(ReportePago.estado == "PENDIENTE")
        ),
        "reembolsos_por_revisar": reembolsos.get("PENDIENTE", 0),
        "reembolsos_por_pagar": reembolsos.get("APROBADO", 0),
        "gastos_por_comprobar": session.scalar(
            select(func.count()).select_from(Gasto).where(
                Gasto.periodo_id == periodo.id, Gasto.comprobacion == "PENDIENTE",
                Gasto.anulado_en.is_(None),
            )
        ),
        "salidas_por_pagar": sum(len(s["salidas"]) for s in por_pagar),
        "transporte_por_pagar": dinero(sum((s["total"] for s in por_pagar), CERO)),
        "antecedentes_sin_ligar": session.scalar(
            select(func.count()).select_from(SaldoHistorico).where(SaldoHistorico.integrante_id.is_(None))
        ),
    }  # fmt: skip


def _flujo_semanal(session: Session, periodo_id: int) -> list[dict[str, Any]]:
    semanas: dict[date, dict[str, Decimal]] = defaultdict(lambda: {"entradas": CERO, "salidas": CERO})
    for m in session.scalars(select(MovimientoCaja).where(MovimientoCaja.periodo_id == periodo_id)):
        if m.tipo not in ("INGRESO", "EGRESO"):
            continue
        signo = -1 if m.revierte_id is not None else 1
        semana = m.fecha - timedelta(days=m.fecha.weekday())
        semanas[semana]["entradas" if m.tipo == "INGRESO" else "salidas"] += m.monto * signo
    return [
        {"semana": s, "entradas": dinero(v["entradas"]), "salidas": dinero(v["salidas"])}
        for s, v in sorted(semanas.items())
    ]


def tablero(session: Session, codigo: str) -> dict[str, Any]:
    periodo = periodo_por_codigo(session, codigo)
    cuotas = resumen_cuotas(session, codigo)
    fondos = listar_fondos(session, codigo)
    totales_fondos = {
        clave: dinero(sum((f[clave] for f in fondos), CERO))
        for clave in ("asignado", "gastado", "comprobado", "comprometido", "disponible", "entregado")
    }
    cuotas_activas = cuotas["totales"]
    cobrable = cuotas_activas["cuotas"] + cuotas_activas["ajustes"]
    return {
        "periodo": codigo,
        "proyeccion": proyectar(session, periodo.id),
        "cuotas": {
            "totales": cuotas_activas,
            "estados": cuotas["estados"],
            "personas": len(cuotas["cuotas"]),
            "sin_cuota": len(cuotas["sin_cuota"]),
            "porcentaje_cobrado": (
                dinero(cuotas_activas["pagado"] * 100 / cobrable) if cobrable > 0 else None
            ),
            "por_vencimiento": cobranza_por_vencimiento(session, periodo.id),
        },
        "fondos": {
            "totales": totales_fondos,
            "sin_responsable": sum(1 for f in fondos if f["pendiente_de_asignacion"]),
            "por_fondo": [
                {k: f[k] for k in ("fondo_periodo_id", "nombre", "comunidad", "microproyecto",
                                   "asignado", "gastado", "comprometido", "disponible",
                                   "porcentaje_usado")}
                for f in fondos
            ],  # fmt: skip
        },
        "recaudacion": resumen_recaudacion(session, periodo.id),
        "flujo_semanal": _flujo_semanal(session, periodo.id),
        "pendientes": pendientes(session, codigo),
    }


def simular(session: Session, codigo: str, cambios: dict[str, Any]) -> dict[str, Any]:
    """Proyección con cambios hipotéticos (cuota, tarifas, plan, fondos y supuestos de la
    demo). Devuelve la vigente y la simulada; no guarda nada."""
    periodo = periodo_por_codigo(session, codigo)
    actual = proyectar(session, periodo.id)
    anidada = session.begin_nested()
    try:
        presupuesto = presupuesto_de(session, periodo.id)
        cuota = cambios.get("cuota")
        if cuota is not None:
            presupuesto.cuota_total = cuota
        for t in cambios.get("tarifas", []):
            tarifa = session.scalar(
                select(TarifaTransporte).where(
                    TarifaTransporte.periodo_id == periodo.id,
                    TarifaTransporte.comunidad_id == t["comunidad_id"],
                    TarifaTransporte.tipo_brigada == t["tipo_brigada"],
                    TarifaTransporte.plazas == t["plazas"],
                    TarifaTransporte.reemplazada_en.is_(None),
                )
            )
            if tarifa is None:
                raise ReglaDeNegocioError("Alguna tarifa de la simulación no existe")
            tarifa.monto = t["monto"]
        for linea in cambios.get("plan", []):
            plan = session.scalar(
                select(PlanTransporte).where(
                    PlanTransporte.periodo_id == periodo.id,
                    PlanTransporte.comunidad_id == linea["comunidad_id"],
                    PlanTransporte.tipo_brigada == linea["tipo_brigada"],
                    PlanTransporte.plazas == linea["plazas"],
                )
            )
            if plan is None:
                raise ReglaDeNegocioError("Alguna línea del plan de la simulación no existe")
            plan.cantidad = linea["cantidad"]
        for f in cambios.get("fondos", []):
            fondo = session.get(FondoPeriodo, f["fondo_periodo_id"])
            if fondo is None or fondo.periodo_id != periodo.id:
                raise ReglaDeNegocioError("Algún fondo de la simulación no es del semestre")
            fondo.asignacion_nueva = f["asignacion_nueva"]
        for s in cambios.get("supuestos", []):
            supuesto = session.scalar(
                select(SupuestoProyeccion).where(
                    SupuestoProyeccion.periodo_id == periodo.id,
                    SupuestoProyeccion.codigo == s["codigo"],
                )
            )
            if supuesto is None:
                raise ReglaDeNegocioError("Algún supuesto de la simulación no existe")
            supuesto.monto = s["monto"]
            if "activo" in s:
                supuesto.activo = s["activo"]
        session.flush()
        simulada = proyectar(session, periodo.id)
    finally:
        anidada.rollback()

    if cuota is not None:
        # Con cuotas ya asignadas, la proyección real suma lo asignado; la simulación
        # muestra qué pasaría si cada integrante activo pagara la cuota simulada.
        cuotas = simulada["ingresos_proyectados"]["cuotas"]
        nuevo = dinero(Decimal(cuota) * cuotas["integrantes_activos"])
        diferencia = nuevo - cuotas["proyectado"]
        cuotas["proyectado"], cuotas["fuente"] = nuevo, "CUOTA_SIMULADA"
        simulada["ingresos_proyectados"]["total"] = dinero(
            simulada["ingresos_proyectados"]["total"] + diferencia
        )
        simulada["resultado_proyectado"] = dinero(simulada["resultado_proyectado"] + diferencia)
    simulada["advertencias"] = [
        "Simulación: no se guardó ningún cambio", *simulada["advertencias"]
    ]
    return {
        "actual": actual,
        "simulada": simulada,
        "diferencia": {
            "ingresos": dinero(
                simulada["ingresos_proyectados"]["total"] - actual["ingresos_proyectados"]["total"]
            ),
            "egresos": dinero(
                simulada["egresos_proyectados"]["total"] - actual["egresos_proyectados"]["total"]
            ),
            "resultado": dinero(simulada["resultado_proyectado"] - actual["resultado_proyectado"]),
        },
    }
