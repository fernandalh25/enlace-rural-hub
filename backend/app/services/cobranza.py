"""Cuotas, pagos, ajustes, comprobantes de pago y estado de cuenta (etapa 8).

Reglas (docs/presupuesto/decisiones.md):
- Las obligaciones nunca cambian; se corrigen con ajustes auditados.
- Un pago se aplica de la obligación más antigua a la más reciente, de cualquier semestre.
  Lo que no se aplica es saldo a favor y se arrastra.
- Un pago de caja siempre tiene fecha y un movimiento en el libro de caja. Su periodo de
  recepción es el semestre en curso, o ninguno: nunca se asigna a O26 por omisión.
- Subir un comprobante no paga nada: Mesa lo valida y entonces se crea un solo pago.
- Desactivar a una persona no cancela sus adeudos.

Los servicios no hacen commit ni revisan roles (lo hacen los endpoints).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, and_, case, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AjusteFinanciero,
    AplicacionPago,
    Comprobante,
    Comunidad,
    CuotaAsignada,
    Gasto,
    Ingreso,
    Integrante,
    IntegranteMicroproyecto,
    IntegrantePeriodo,
    Microproyecto,
    MovimientoCaja,
    Obligacion,
    Pago,
    Periodo,
    PresupuestoSemestral,
    Reembolso,
    ReportePago,
    Rifa,
    RifaParticipacion,
    SaldoHistorico,
    saldos_obligaciones,
    saldos_pagos,
)
from app.models.enums import EstadoPeriodo, OrigenPago, TipoAjuste, TipoCuota
from app.services.auditoria import registrar_auditoria
from app.services.errores import (
    ConflictoError,
    NoEncontradoError,
    ReglaDeNegocioError,
    ValidacionError,
)
from app.services.presupuesto import (
    ahora,
    es_base_demo,
    exigir_finanzas_abiertas,
    exigir_version,
    periodo_por_codigo,
    tocar,
)
from app.services.proyeccion import CERO, dinero, parcialidades_vigentes, presupuesto_de

REDONDEO_MAXIMO = Decimal("1.00")


# --- Utilidades ---------------------------------------------------------------------


def hoy() -> date:
    return ahora().date()


def periodo_de_recepcion(session: Session, fecha: date) -> Periodo | None:
    """El semestre en curso en esa fecha: el que la contiene en sus fechas o, si no tiene
    fechas, el periodo abierto. Si no hay ninguno, el pago queda sin periodo."""
    por_fechas = session.scalar(
        select(Periodo).where(
            Periodo.fecha_inicio.is_not(None),
            Periodo.fecha_fin.is_not(None),
            Periodo.fecha_inicio <= fecha,
            Periodo.fecha_fin >= fecha,
        )
    )
    if por_fechas is not None:
        return por_fechas
    abierto = session.scalar(select(Periodo).where(Periodo.estado == EstadoPeriodo.ABIERTO))
    if abierto is None:
        return None
    if abierto.fecha_inicio and fecha < abierto.fecha_inicio:
        return None
    if abierto.fecha_fin and fecha > abierto.fecha_fin:
        return None
    return abierto


def exigir_periodo_financiero_abierto(session: Session, periodo_id: int | None) -> None:
    """Un movimiento nuevo no puede caer en un semestre con cierre financiero."""
    if periodo_id is None:
        return
    presupuesto = session.scalar(
        select(PresupuestoSemestral).where(PresupuestoSemestral.periodo_id == periodo_id)
    )
    if presupuesto is not None:
        exigir_finanzas_abiertas(presupuesto)


def integrante(session: Session, integrante_id: int) -> Integrante:
    persona = session.get(Integrante, integrante_id)
    if persona is None:
        raise NoEncontradoError("No existe la persona")
    return persona


def exigir_fecha_pasada(fecha: date, que: str = "La fecha") -> None:
    if fecha > hoy():
        raise ReglaDeNegocioError(f"{que} no puede ser futura")


def comprobante_libre(
    session: Session, comprobante_id: int, *, usuario_id: int | None = None
) -> Comprobante:
    """El archivo existe, lo subió quien lo usa (si se indica) y no respalda otra cosa."""
    comprobante = session.get(Comprobante, comprobante_id)
    if comprobante is None or (usuario_id is not None and comprobante.subido_por != usuario_id):
        raise NoEncontradoError("No existe el comprobante")
    usos = [
        select(ReportePago.id).where(ReportePago.comprobante_id == comprobante_id),
        select(Reembolso.id).where(Reembolso.comprobante_id == comprobante_id),
        select(Gasto.id).where(Gasto.comprobante_id == comprobante_id),
        select(Ingreso.id).where(Ingreso.comprobante_id == comprobante_id),
        select(MovimientoCaja.id).where(MovimientoCaja.comprobante_id == comprobante_id),
    ]
    if any(session.scalar(consulta.limit(1)) is not None for consulta in usos):
        raise ConflictoError("Ese comprobante ya respalda otro movimiento")
    return comprobante


def _violacion(error: IntegrityError) -> str:
    diagnostico = getattr(getattr(error, "orig", None), "diag", None)
    return getattr(diagnostico, "message_primary", None) or "La base rechazó el cambio"


def confirmar_reglas(session: Session) -> None:
    """Corre ahora las reglas diferidas (saldos, movimientos, asignaciones) para responder
    con un error claro en lugar de fallar al confirmar la transacción."""
    try:
        session.flush()
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
    except IntegrityError as error:
        raise ConflictoError(f"{_violacion(error)}; vuelve a cargar e intenta de nuevo") from None


# --- Saldos -------------------------------------------------------------------------


def _obligaciones_pendientes(session: Session, integrante_id: int) -> list[tuple[int, Decimal]]:
    """De la más antigua a la más reciente: vencimiento, semestre y número."""
    filas = session.execute(
        select(saldos_obligaciones.c.obligacion_id, saldos_obligaciones.c.pendiente)
        .join(Periodo, Periodo.id == saldos_obligaciones.c.periodo_id)
        .where(
            saldos_obligaciones.c.integrante_id == integrante_id,
            saldos_obligaciones.c.pendiente > 0,
        )
        .order_by(
            Periodo.anio,
            Periodo.temporada.desc(),
            saldos_obligaciones.c.fecha_vencimiento.asc().nulls_last(),
            saldos_obligaciones.c.numero,
            saldos_obligaciones.c.obligacion_id,
        )
    ).all()
    return [(i, Decimal(p)) for i, p in filas]


def _aplicar(
    session: Session, pago_id: int, integrante_id: int, disponible: Decimal, usuario_id: int
) -> list[dict[str, Any]]:
    aplicaciones = []
    for obligacion_id, pendiente in _obligaciones_pendientes(session, integrante_id):
        if disponible <= 0:
            break
        parte = min(disponible, pendiente)
        session.add(
            AplicacionPago(
                integrante_id=integrante_id, pago_id=pago_id, obligacion_id=obligacion_id,
                monto=parte, creado_por=usuario_id,
            )  # fmt: skip
        )
        aplicaciones.append({"obligacion_id": obligacion_id, "monto": parte})
        disponible -= parte
    session.flush()
    return aplicaciones


def saldo_obligacion(session: Session, obligacion_id: int) -> Decimal:
    return Decimal(session.scalar(text("SELECT saldo_obligacion(:i)"), {"i": obligacion_id}))


def saldo_pago(session: Session, pago_id: int) -> Decimal:
    return Decimal(session.scalar(text("SELECT saldo_pago(:i)"), {"i": pago_id}))


# --- Cuotas -------------------------------------------------------------------------


@dataclass
class CuotaNueva:
    integrante_id: int
    tipo: str
    monto: Decimal | None = None
    motivo: str | None = None


def asignar_cuotas(
    session: Session, codigo: str, cuotas: list[CuotaNueva], *, usuario_id: int
) -> list[CuotaAsignada]:
    """Asigna la cuota del semestre a personas que todavía no la tienen.

    Es explícito por persona: nunca se asigna a todo el padrón por omisión (hay personas
    que quedaron fuera de la carga a propósito). Ordinaria: una obligación por parcialidad
    vigente. Especial o de última brigada: una sola, con la última fecha. De $0: sin
    obligaciones. Todo lo que no es ordinario exige motivo.
    """
    periodo = periodo_por_codigo(session, codigo)
    presupuesto = presupuesto_de(session, periodo.id)
    exigir_finanzas_abiertas(presupuesto)
    parcialidades = parcialidades_vigentes(session, periodo.id)
    if not parcialidades:
        raise ReglaDeNegocioError("Configura primero las parcialidades del semestre")
    if sum((p.monto for p in parcialidades), CERO) != presupuesto.cuota_total:
        raise ReglaDeNegocioError("Las parcialidades vigentes no suman la cuota del semestre")

    ids = [c.integrante_id for c in cuotas]
    errores: list[dict[str, Any]] = []
    if len(set(ids)) != len(ids):
        errores.append({"indice": None, "detalle": "Una persona aparece dos veces"})
    inscritos = dict(
        session.execute(
            select(Integrante.id, Integrante.activo)
            .join(IntegrantePeriodo, IntegrantePeriodo.integrante_id == Integrante.id)
            .where(IntegrantePeriodo.periodo_id == periodo.id, Integrante.id.in_(ids))
        ).all()
    )
    con_cuota = set(
        session.scalars(
            select(CuotaAsignada.integrante_id).where(
                CuotaAsignada.periodo_id == periodo.id, CuotaAsignada.integrante_id.in_(ids)
            )
        )
    )
    for indice, cuota in enumerate(cuotas):
        if cuota.integrante_id not in inscritos:
            errores.append({"indice": indice, "detalle": f"No está inscrita en {codigo}"})
        elif not inscritos[cuota.integrante_id]:
            errores.append({"indice": indice, "detalle": "Está inactiva; no recibe cuota nueva"})
        elif cuota.integrante_id in con_cuota:
            errores.append({"indice": indice, "detalle": f"Ya tiene cuota en {codigo}"})
        if cuota.tipo != TipoCuota.ORDINARIA and not (cuota.motivo or "").strip():
            errores.append({"indice": indice, "detalle": "Una cuota especial o de $0 lleva motivo"})
        if cuota.tipo in (TipoCuota.ESPECIAL, TipoCuota.ULTIMA_BRIGADA) and not (
            cuota.monto and cuota.monto > 0
        ):
            errores.append({"indice": indice, "detalle": "Indica el monto de la cuota especial"})
    if errores:
        raise ValidacionError("No se asignó ninguna cuota", errores)

    ultima = parcialidades[-1]
    creadas = []
    for cuota in cuotas:
        monto = {
            TipoCuota.ORDINARIA: presupuesto.cuota_total,
            TipoCuota.CUOTA_CERO: CERO,
        }.get(TipoCuota(cuota.tipo), cuota.monto)
        registro = CuotaAsignada(
            integrante_id=cuota.integrante_id, periodo_id=periodo.id, tipo=cuota.tipo,
            monto=dinero(monto), motivo=(cuota.motivo or "").strip() or None,
            creado_por=usuario_id,
        )  # fmt: skip
        session.add(registro)
        session.flush()
        if cuota.tipo == TipoCuota.ORDINARIA:
            obligaciones = [
                Obligacion(
                    integrante_id=cuota.integrante_id, periodo_id=periodo.id,
                    cuota_asignada_id=registro.id, numero=p.numero, vencimiento_id=p.id,
                    fecha_vencimiento=p.fecha_limite, monto=p.monto, creado_por=usuario_id,
                )  # fmt: skip
                for p in parcialidades
            ]
        elif cuota.tipo == TipoCuota.CUOTA_CERO:
            obligaciones = []
        else:
            obligaciones = [
                Obligacion(
                    integrante_id=cuota.integrante_id, periodo_id=periodo.id,
                    cuota_asignada_id=registro.id, numero=1,
                    fecha_vencimiento=ultima.fecha_limite, monto=registro.monto,
                    creado_por=usuario_id,
                )  # fmt: skip
            ]
        session.add_all(obligaciones)
        session.flush()
        registrar_auditoria(
            session, usuario_id=usuario_id, accion="ASIGNAR_CUOTA", entidad="cuotas_asignadas",
            entidad_id=registro.id,
            despues={"periodo": codigo, "integrante_id": cuota.integrante_id,
                     "tipo": cuota.tipo, "monto": str(registro.monto),
                     "obligaciones": len(obligaciones), "motivo": registro.motivo},
        )  # fmt: skip
        creadas.append(registro)
    return creadas


def _estado_cuota(tipo: str, monto: Decimal, pagado: Decimal, pendiente: Decimal) -> str:
    if tipo == TipoCuota.CUOTA_CERO:
        return "CUOTA_CERO"
    if pendiente <= 0:
        return "LIQUIDADO"
    return "SIN_PAGO" if pagado <= 0 else "PARCIAL"


def _personas() -> Select:
    mp = (
        select(IntegranteMicroproyecto.integrante_id, Microproyecto.codigo.label("microproyecto"))
        .join(Microproyecto, Microproyecto.id == IntegranteMicroproyecto.microproyecto_id)
        .where(IntegranteMicroproyecto.hasta.is_(None))
        .subquery()
    )
    return (
        select(
            Integrante.id, Integrante.nombre, Integrante.activo,
            Comunidad.nombre.label("comunidad"), Integrante.comunidad_id, mp.c.microproyecto,
        )  # fmt: skip
        .join(Comunidad, Comunidad.id == Integrante.comunidad_id)
        .outerjoin(mp, mp.c.integrante_id == Integrante.id)
    )


def resumen_cuotas(session: Session, codigo: str) -> dict[str, Any]:
    """Tabla de Mesa: la cuota de cada persona inscrita, con lo pagado, lo pendiente, lo
    vencido, sus adeudos de otros semestres y su saldo a favor."""
    periodo = periodo_por_codigo(session, codigo)
    hoy_ = hoy()
    personas = {
        fila.id: fila
        for fila in session.execute(
            _personas()
            .join(IntegrantePeriodo, IntegrantePeriodo.integrante_id == Integrante.id)
            .where(IntegrantePeriodo.periodo_id == periodo.id)
        )
    }
    ids = list(personas)
    del_semestre = {
        fila.integrante_id: fila
        for fila in session.execute(
            select(
                saldos_obligaciones.c.integrante_id,
                func.sum(saldos_obligaciones.c.pagado).label("pagado"),
                func.sum(saldos_obligaciones.c.ajustes).label("ajustes"),
                func.sum(saldos_obligaciones.c.pendiente).label("pendiente"),
                func.sum(
                    case(
                        (saldos_obligaciones.c.fecha_vencimiento < hoy_,
                         saldos_obligaciones.c.pendiente),
                        else_=0,
                    )
                ).label("vencido"),
                func.min(
                    case(
                        (saldos_obligaciones.c.pendiente > 0,
                         saldos_obligaciones.c.fecha_vencimiento),
                    )
                ).label("proximo_vencimiento"),
            )
            .where(saldos_obligaciones.c.periodo_id == periodo.id)
            .group_by(saldos_obligaciones.c.integrante_id)
        )
    }  # fmt: skip
    anteriores = dict(
        session.execute(
            select(saldos_obligaciones.c.integrante_id, func.sum(saldos_obligaciones.c.pendiente))
            .where(
                saldos_obligaciones.c.periodo_id != periodo.id,
                saldos_obligaciones.c.integrante_id.in_(ids),
            )
            .group_by(saldos_obligaciones.c.integrante_id)
        ).all()
    )
    a_favor = dict(
        session.execute(
            select(saldos_pagos.c.integrante_id, func.sum(saldos_pagos.c.disponible))
            .where(saldos_pagos.c.integrante_id.in_(ids))
            .group_by(saldos_pagos.c.integrante_id)
        ).all()
    )
    reportes = dict(
        session.execute(
            select(ReportePago.integrante_id, func.count())
            .where(ReportePago.estado == "PENDIENTE", ReportePago.integrante_id.in_(ids))
            .group_by(ReportePago.integrante_id)
        ).all()
    )
    filas = []
    for cuota in session.scalars(
        select(CuotaAsignada).where(CuotaAsignada.periodo_id == periodo.id)
    ):
        persona = personas.get(cuota.integrante_id)
        s = del_semestre.get(cuota.integrante_id)
        pagado = dinero(s.pagado if s else 0)
        pendiente = dinero(s.pendiente if s else 0)
        filas.append(
            {
                "cuota_id": cuota.id,
                "integrante_id": cuota.integrante_id,
                "nombre": persona.nombre if persona else None,
                "comunidad": persona.comunidad if persona else None,
                "microproyecto": persona.microproyecto if persona else None,
                "activo": persona.activo if persona else None,
                "tipo": cuota.tipo,
                "monto": dinero(cuota.monto),
                "pagado": pagado,
                "ajustes": dinero(s.ajustes if s else 0),
                "pendiente": pendiente,
                "vencido": dinero(s.vencido if s else 0),
                "proximo_vencimiento": s.proximo_vencimiento if s else None,
                "estado": _estado_cuota(cuota.tipo, cuota.monto, pagado, pendiente),
                "adeudo_anterior": dinero(anteriores.get(cuota.integrante_id)),
                "saldo_a_favor": dinero(a_favor.get(cuota.integrante_id)),
                "reportes_pendientes": reportes.get(cuota.integrante_id, 0),
                "importada": cuota.importacion_id is not None,
            }
        )
    filas.sort(key=lambda f: ((f["comunidad"] or ""), (f["nombre"] or "")))
    asignadas = {f["integrante_id"] for f in filas}
    sin_cuota = [
        {"integrante_id": p.id, "nombre": p.nombre, "comunidad": p.comunidad,
         "microproyecto": p.microproyecto, "activo": p.activo}
        for p in sorted(personas.values(), key=lambda p: (p.comunidad, p.nombre))
        if p.id not in asignadas
    ]  # fmt: skip
    estados: dict[str, int] = defaultdict(int)
    for f in filas:
        estados[f["estado"]] += 1
    activos = [f for f in filas if f["activo"]]
    totales = {
        "cuotas": dinero(sum((f["monto"] for f in filas), CERO)),
        "pagado": dinero(sum((f["pagado"] for f in filas), CERO)),
        "ajustes": dinero(sum((f["ajustes"] for f in filas), CERO)),
        "pendiente": dinero(sum((f["pendiente"] for f in filas), CERO)),
        "vencido": dinero(sum((f["vencido"] for f in filas), CERO)),
        "pendiente_activos": dinero(sum((f["pendiente"] for f in activos), CERO)),
        "adeudo_anterior": dinero(sum((f["adeudo_anterior"] for f in filas), CERO)),
        "saldo_a_favor": dinero(sum((f["saldo_a_favor"] for f in filas), CERO)),
    }
    return {
        "periodo": codigo,
        "cuotas": filas,
        "sin_cuota": sin_cuota,
        "estados": dict(estados),
        "totales": totales,
    }


def cobranza_por_vencimiento(session: Session, periodo_id: int) -> list[dict[str, Any]]:
    """Esperado, pagado y pendiente por fecha de vencimiento (para la gráfica de Mesa)."""
    filas = session.execute(
        select(
            saldos_obligaciones.c.fecha_vencimiento,
            func.sum(saldos_obligaciones.c.monto + saldos_obligaciones.c.ajustes),
            func.sum(saldos_obligaciones.c.pagado),
            func.sum(saldos_obligaciones.c.pendiente),
        )
        .where(saldos_obligaciones.c.periodo_id == periodo_id)
        .group_by(saldos_obligaciones.c.fecha_vencimiento)
        .order_by(saldos_obligaciones.c.fecha_vencimiento.asc().nulls_last())
    ).all()
    return [
        {"fecha": f, "esperado": dinero(e), "pagado": dinero(p), "pendiente": dinero(x)}
        for f, e, p, x in filas
    ]


# --- Pagos --------------------------------------------------------------------------


def registrar_pago(
    session: Session,
    *,
    integrante_id: int,
    monto: Decimal,
    fecha: date,
    referencia: str | None,
    nota: str | None,
    usuario_id: int,
    comprobante_id: int | None = None,
) -> tuple[Pago, list[dict[str, Any]]]:
    """Pago de caja: el pago, su movimiento de ingreso en la caja central y sus
    aplicaciones a las obligaciones pendientes más antiguas."""
    integrante(session, integrante_id)
    if monto <= 0:
        raise ReglaDeNegocioError("El monto debe ser mayor que 0")
    exigir_fecha_pasada(fecha, "La fecha del pago")
    periodo = periodo_de_recepcion(session, fecha)
    periodo_id = periodo.id if periodo else None
    exigir_periodo_financiero_abierto(session, periodo_id)
    simulado = es_base_demo(session)
    pago = Pago(
        integrante_id=integrante_id, origen=OrigenPago.CAJA, monto=dinero(monto), fecha=fecha,
        periodo_recepcion_id=periodo_id, referencia=referencia, nota=nota,
        creado_por=usuario_id, simulado=simulado,
    )  # fmt: skip
    session.add(pago)
    session.flush()
    session.add(
        MovimientoCaja(
            fecha=fecha, periodo_id=periodo_id, tipo="INGRESO", monto=pago.monto,
            cuenta="CENTRAL", pago_id=pago.id, referencia=referencia,
            comprobante_id=comprobante_id, nota="Pago de cuota", creado_por=usuario_id,
            simulado=simulado,
        )  # fmt: skip
    )
    session.flush()
    aplicaciones = _aplicar(session, pago.id, integrante_id, pago.monto, usuario_id)
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="REGISTRAR_PAGO", entidad="pagos",
        entidad_id=pago.id,
        despues={"integrante_id": integrante_id, "monto": str(pago.monto),
                 "fecha": fecha.isoformat(), "periodo_recepcion_id": periodo_id,
                 "aplicado": str(sum((a["monto"] for a in aplicaciones), CERO))},
    )  # fmt: skip
    confirmar_reglas(session)
    return pago, aplicaciones


def anular_pago(session: Session, pago_id: int, *, motivo: str, usuario_id: int) -> Pago:
    """Anula un pago de caja: sus aplicaciones, el pago y, en el libro, un reverso.
    Los pagos históricos no se anulan desde la API."""
    pago = session.get(Pago, pago_id)
    if pago is None:
        raise NoEncontradoError("No existe el pago")
    if pago.origen != OrigenPago.CAJA:
        raise ReglaDeNegocioError("Los pagos históricos no se anulan; corrige con un ajuste")
    if pago.anulado_en is not None:
        raise ConflictoError("El pago ya estaba anulado")
    exigir_periodo_financiero_abierto(session, pago.periodo_recepcion_id)
    motivo = _motivo(motivo)
    momento = ahora()
    marca = {"anulado_en": momento, "anulado_por": usuario_id, "motivo_anulacion": motivo}
    session.execute(
        update(AplicacionPago)
        .where(AplicacionPago.pago_id == pago.id, AplicacionPago.anulado_en.is_(None))
        .values(**marca)
    )
    session.execute(update(Pago).where(Pago.id == pago.id).values(**marca))
    original = session.scalar(
        select(MovimientoCaja).where(
            MovimientoCaja.pago_id == pago.id, MovimientoCaja.revierte_id.is_(None)
        )
    )
    if original is not None:
        session.add(_reverso(original, usuario_id, motivo))
    session.flush()
    session.refresh(pago)
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="ANULAR_PAGO", entidad="pagos",
        entidad_id=pago.id, despues={"motivo": motivo},
    )  # fmt: skip
    confirmar_reglas(session)
    return pago


def _reverso(original: MovimientoCaja, usuario_id: int, motivo: str) -> MovimientoCaja:
    return MovimientoCaja(
        fecha=hoy(), periodo_id=original.periodo_id, tipo=original.tipo, monto=original.monto,
        cuenta=original.cuenta, custodio_id=original.custodio_id,
        fondo_periodo_id=original.fondo_periodo_id, pago_id=original.pago_id,
        ingreso_id=original.ingreso_id, gasto_id=original.gasto_id, revierte_id=original.id,
        referencia=original.referencia, nota=f"Reverso: {motivo}"[:500],
        creado_por=usuario_id, simulado=original.simulado,
    )  # fmt: skip


def _motivo(motivo: str | None) -> str:
    motivo = (motivo or "").strip()
    if not motivo:
        raise ReglaDeNegocioError("Indica el motivo")
    return motivo[:500]


def aplicar_saldo_a_favor(session: Session, integrante_id: int, *, usuario_id: int) -> list[dict]:
    """Aplica el saldo a favor de la persona a sus obligaciones pendientes más antiguas."""
    integrante(session, integrante_id)
    aplicaciones = []
    pagos = session.execute(
        select(saldos_pagos.c.pago_id, saldos_pagos.c.disponible)
        .where(saldos_pagos.c.integrante_id == integrante_id, saldos_pagos.c.disponible > 0)
        .order_by(saldos_pagos.c.fecha.asc().nulls_first(), saldos_pagos.c.pago_id)
    ).all()
    for pago_id, disponible in pagos:
        aplicaciones += [
            {**a, "pago_id": pago_id}
            for a in _aplicar(session, pago_id, integrante_id, Decimal(disponible), usuario_id)
        ]
    if not aplicaciones:
        raise ReglaDeNegocioError("No hay saldo a favor que aplicar o no hay adeudos")
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="APLICAR_SALDO_A_FAVOR", entidad="integrantes",
        entidad_id=integrante_id,
        despues={"aplicado": str(sum((a["monto"] for a in aplicaciones), CERO))},
    )  # fmt: skip
    confirmar_reglas(session)
    return aplicaciones


# --- Ajustes ------------------------------------------------------------------------


def ajustar(
    session: Session,
    *,
    tipo: str,
    motivo: str,
    usuario_id: int,
    obligacion_id: int | None = None,
    pago_id: int | None = None,
    monto: Decimal | None = None,
) -> AjusteFinanciero:
    """Ajuste manual de Mesa. CANCELACION deja la obligación en 0; CORRECCION cambia su
    saldo (con signo); REDONDEO quita hasta $1; SALDO_A_FAVOR corrige el saldo a favor de un
    pago. Guarda el saldo anterior y el posterior; no crea movimientos de caja."""
    motivo = _motivo(motivo)
    if (obligacion_id is None) == (pago_id is None):
        raise ReglaDeNegocioError("Indica una obligación o un pago")
    if tipo == TipoAjuste.SALDO_A_FAVOR:
        if pago_id is None:
            raise ReglaDeNegocioError("El ajuste de saldo a favor va sobre un pago")
        pago = session.get(Pago, pago_id)
        if pago is None:
            raise NoEncontradoError("No existe el pago")
        if pago.anulado_en is not None:
            raise ReglaDeNegocioError("El pago está anulado")
        dueno, periodo_id, anterior = pago.integrante_id, pago.periodo_recepcion_id, saldo_pago(
            session, pago_id
        )
    else:
        if obligacion_id is None:
            raise ReglaDeNegocioError("Este ajuste va sobre una obligación")
        obligacion = session.get(Obligacion, obligacion_id)
        if obligacion is None:
            raise NoEncontradoError("No existe la obligación")
        dueno, periodo_id = obligacion.integrante_id, obligacion.periodo_id
        anterior = saldo_obligacion(session, obligacion_id)
    exigir_periodo_financiero_abierto(session, periodo_id)

    if tipo == TipoAjuste.CANCELACION:
        if anterior <= 0:
            raise ReglaDeNegocioError("La obligación no tiene saldo pendiente")
        monto = -anterior
    elif monto is None or monto == 0:
        raise ReglaDeNegocioError("Indica el importe del ajuste (con signo)")
    elif tipo == TipoAjuste.REDONDEO and not (-REDONDEO_MAXIMO <= monto < 0):
        raise ReglaDeNegocioError("Un redondeo resta como máximo $1.00")
    monto = dinero(monto)
    posterior = anterior + monto
    if posterior < 0:
        raise ReglaDeNegocioError(f"El saldo quedaría negativo ({posterior})")
    ajuste = AjusteFinanciero(
        integrante_id=dueno, obligacion_id=obligacion_id, pago_id=pago_id, tipo=tipo,
        monto=monto, saldo_anterior=anterior, saldo_posterior=posterior, motivo=motivo,
        creado_por=usuario_id,
    )  # fmt: skip
    session.add(ajuste)
    try:
        session.flush()
    except IntegrityError as error:
        raise ConflictoError(f"{_violacion(error)}; vuelve a cargar") from None
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="AJUSTE_FINANCIERO",
        entidad="ajustes_financieros", entidad_id=ajuste.id,
        despues={"tipo": tipo, "monto": str(monto), "saldo_anterior": str(anterior),
                 "saldo_posterior": str(posterior), "motivo": motivo},
    )  # fmt: skip
    confirmar_reglas(session)
    return ajuste


# --- Comprobantes de pago (reportes) ------------------------------------------------


def crear_reporte(
    session: Session,
    *,
    integrante_id: int,
    monto: Decimal,
    fecha_pago: date,
    referencia: str | None,
    comprobante_id: int,
    usuario_id: int,
) -> ReportePago:
    integrante(session, integrante_id)
    if monto <= 0:
        raise ReglaDeNegocioError("El monto debe ser mayor que 0")
    exigir_fecha_pasada(fecha_pago, "La fecha del pago")
    comprobante_libre(session, comprobante_id, usuario_id=usuario_id)
    reporte = ReportePago(
        integrante_id=integrante_id, monto_reportado=dinero(monto), fecha_pago=fecha_pago,
        referencia=referencia, comprobante_id=comprobante_id, creado_por=usuario_id,
        simulado=es_base_demo(session),
    )  # fmt: skip
    session.add(reporte)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="REPORTAR_PAGO", entidad="reportes_pago",
        entidad_id=reporte.id,
        despues={"monto": str(reporte.monto_reportado), "fecha_pago": fecha_pago.isoformat()},
    )  # fmt: skip
    return reporte


def _reporte_pendiente(session: Session, reporte_id: int, version: int) -> ReportePago:
    reporte = session.scalar(
        select(ReportePago).where(ReportePago.id == reporte_id).with_for_update()
    )
    if reporte is None:
        raise NoEncontradoError("No existe el comprobante de pago")
    exigir_version(reporte, version)
    if reporte.estado != "PENDIENTE":
        raise ConflictoError("Ese comprobante ya se revisó")
    return reporte


def validar_reporte(
    session: Session, reporte_id: int, *, version: int, usuario_id: int, nota: str | None = None
) -> tuple[ReportePago, Pago]:
    """Mesa confirma que el dinero llegó: se crea un solo pago con el monto y la fecha del
    comprobante, y se aplica a los adeudos más antiguos."""
    reporte = _reporte_pendiente(session, reporte_id, version)
    pago, _ = registrar_pago(
        session, integrante_id=reporte.integrante_id, monto=reporte.monto_reportado,
        fecha=reporte.fecha_pago, referencia=reporte.referencia,
        nota=nota or f"Comprobante de pago {reporte.id}", usuario_id=usuario_id,
        comprobante_id=reporte.comprobante_id,
    )  # fmt: skip
    momento = ahora()
    reporte.estado, reporte.pago_id = "VALIDADO", pago.id
    reporte.revisado_por, reporte.revisado_en = usuario_id, momento
    tocar(reporte, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="VALIDAR_COMPROBANTE_PAGO",
        entidad="reportes_pago", entidad_id=reporte.id, despues={"pago_id": pago.id},
    )  # fmt: skip
    return reporte, pago


def rechazar_reporte(
    session: Session, reporte_id: int, *, version: int, motivo: str, usuario_id: int
) -> ReportePago:
    reporte = _reporte_pendiente(session, reporte_id, version)
    momento = ahora()
    reporte.estado, reporte.motivo_rechazo = "RECHAZADO", _motivo(motivo)
    reporte.revisado_por, reporte.revisado_en = usuario_id, momento
    tocar(reporte, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="RECHAZAR_COMPROBANTE_PAGO",
        entidad="reportes_pago", entidad_id=reporte.id, despues={"motivo": reporte.motivo_rechazo},
    )  # fmt: skip
    return reporte


def listar_reportes(
    session: Session, *, estado: str | None = None, integrante_id: int | None = None
) -> list[dict[str, Any]]:
    consulta = (
        select(ReportePago, Integrante.nombre, Comunidad.nombre, Pago.anulado_en)
        .join(Integrante, Integrante.id == ReportePago.integrante_id)
        .join(Comunidad, Comunidad.id == Integrante.comunidad_id)
        .outerjoin(Pago, Pago.id == ReportePago.pago_id)
        .order_by(ReportePago.creado_en.desc())
    )
    if estado:
        consulta = consulta.where(ReportePago.estado == estado)
    if integrante_id is not None:
        consulta = consulta.where(ReportePago.integrante_id == integrante_id)
    return [
        {
            "id": r.id, "integrante_id": r.integrante_id, "nombre": nombre,
            "comunidad": comunidad, "monto": dinero(r.monto_reportado),
            "fecha_pago": r.fecha_pago, "referencia": r.referencia, "estado": r.estado,
            "comprobante_id": r.comprobante_id, "motivo_rechazo": r.motivo_rechazo,
            "pago_id": r.pago_id, "pago_anulado": anulado is not None,
            "creado_en": r.creado_en, "revisado_en": r.revisado_en, "version": r.version,
            "simulado": r.simulado,
        }  # fmt: skip
        for r, nombre, comunidad, anulado in session.execute(consulta)
    ]


# --- Estado de cuenta ---------------------------------------------------------------


def periodo_actual(session: Session) -> Periodo | None:
    """El semestre abierto o, si no hay, el más reciente con presupuesto."""
    abierto = session.scalar(select(Periodo).where(Periodo.estado == EstadoPeriodo.ABIERTO))
    if abierto is not None:
        return abierto
    return session.scalar(
        select(Periodo)
        .join(PresupuestoSemestral, PresupuestoSemestral.periodo_id == Periodo.id)
        .order_by(Periodo.anio.desc(), Periodo.temporada.asc())
        .limit(1)
    )


def estado_de_cuenta(session: Session, integrante_id: int) -> dict[str, Any]:
    """Adeudos anteriores, cuota actual, pagos, saldo a favor, ajustes, comprobantes y
    rifas de una persona. Solo sus datos."""
    persona = session.execute(_personas().where(Integrante.id == integrante_id)).one_or_none()
    if persona is None:
        raise NoEncontradoError("No existe la persona")
    actual = periodo_actual(session)
    actual_id = actual.id if actual else None
    codigos = dict(session.execute(select(Periodo.id, Periodo.codigo)).all())
    hoy_ = hoy()

    obligaciones = [
        {
            "id": f.obligacion_id, "periodo": codigos.get(f.periodo_id), "numero": f.numero,
            "fecha_vencimiento": f.fecha_vencimiento, "monto": dinero(f.monto),
            "ajustes": dinero(f.ajustes), "pagado": dinero(f.pagado),
            "pendiente": dinero(f.pendiente),
            "estado": (
                "PAGADA" if f.pendiente <= 0
                else "VENCIDA" if f.fecha_vencimiento and f.fecha_vencimiento < hoy_
                else "PARCIAL" if f.pagado > 0 else "PENDIENTE"
            ),
            "del_semestre_actual": f.periodo_id == actual_id,
        }  # fmt: skip
        for f in session.execute(
            select(saldos_obligaciones)
            .join(Periodo, Periodo.id == saldos_obligaciones.c.periodo_id)
            .where(saldos_obligaciones.c.integrante_id == integrante_id)
            .order_by(Periodo.anio, Periodo.temporada.desc(),
                      saldos_obligaciones.c.fecha_vencimiento, saldos_obligaciones.c.numero)
        )
    ]  # fmt: skip
    cuotas = []
    for c in session.scalars(
        select(CuotaAsignada)
        .join(Periodo, Periodo.id == CuotaAsignada.periodo_id)
        .where(CuotaAsignada.integrante_id == integrante_id)
        .order_by(Periodo.anio, Periodo.temporada.desc())
    ):
        propias = [o for o in obligaciones if o["periodo"] == codigos.get(c.periodo_id)]
        pagado = dinero(sum((o["pagado"] for o in propias), CERO))
        pendiente = dinero(sum((o["pendiente"] for o in propias), CERO))
        cuotas.append(
            {"periodo": codigos.get(c.periodo_id), "tipo": c.tipo, "monto": dinero(c.monto),
             "motivo": c.motivo, "pagado": pagado, "pendiente": pendiente,
             "estado": _estado_cuota(c.tipo, c.monto, pagado, pendiente)}
        )  # fmt: skip
    pagos = [
        {
            "id": p.pago_id, "origen": p.origen, "fecha": p.fecha, "monto": dinero(p.monto),
            "periodo_recepcion": codigos.get(p.periodo_recepcion_id),
            "aplicado": dinero(p.aplicado), "disponible": dinero(p.disponible),
            "anulado": p.anulado, "referencia": p.referencia,
        }  # fmt: skip
        for p in session.execute(
            select(saldos_pagos, Pago.referencia.label("referencia"))
            .join(Pago, Pago.id == saldos_pagos.c.pago_id)
            .where(saldos_pagos.c.integrante_id == integrante_id)
            .order_by(saldos_pagos.c.fecha.asc().nulls_first(), saldos_pagos.c.pago_id)
        )
    ]
    ajustes = [
        {"id": a.id, "tipo": a.tipo, "monto": dinero(a.monto),
         "saldo_anterior": dinero(a.saldo_anterior), "saldo_posterior": dinero(a.saldo_posterior),
         "motivo": a.motivo, "obligacion_id": a.obligacion_id, "pago_id": a.pago_id,
         "creado_en": a.creado_en}
        for a in session.scalars(
            select(AjusteFinanciero)
            .where(AjusteFinanciero.integrante_id == integrante_id)
            .order_by(AjusteFinanciero.creado_en)
        )
    ]  # fmt: skip
    rifas = [
        {"id": rp.id, "periodo": codigos.get(rifa.periodo_id), "rifa": rifa.nombre,
         "codigo": rifa.codigo, "boletos_asignados": rp.boletos_asignados,
         "boletos_vendidos": rp.boletos_vendidos, "estado": rp.estado,
         "cumplimiento_historico": rp.cumplimiento_historico,
         "precio_boleto": dinero(rifa.precio_boleto),
         "esperado": dinero(rifa.precio_boleto * rp.boletos_asignados),
         "entregado": dinero(entregado), "fecha_limite": rifa.fecha_limite}
        for rp, rifa, entregado in session.execute(
            select(RifaParticipacion, Rifa, func.coalesce(func.sum(Ingreso.monto), 0))
            .join(Rifa, Rifa.id == RifaParticipacion.rifa_id)
            .outerjoin(Ingreso, and_(Ingreso.rifa_participacion_id == RifaParticipacion.id,
                                     Ingreso.anulado_en.is_(None)))
            .where(RifaParticipacion.integrante_id == integrante_id)
            .group_by(RifaParticipacion.id, Rifa.id)
            .order_by(Rifa.periodo_id, Rifa.codigo)
        )
    ]  # fmt: skip

    adeudo_anterior = dinero(
        sum((o["pendiente"] for o in obligaciones if not o["del_semestre_actual"]), CERO)
    )
    cuota_actual = dinero(
        sum((o["pendiente"] for o in obligaciones if o["del_semestre_actual"]), CERO)
    )
    vencido = dinero(sum((o["pendiente"] for o in obligaciones if o["estado"] == "VENCIDA"), CERO))
    saldo_a_favor = dinero(sum((p["disponible"] for p in pagos), CERO))
    proxima = next(
        (o for o in obligaciones if o["pendiente"] > 0 and o["fecha_vencimiento"]), None
    )
    return {
        "integrante": {
            "id": persona.id, "nombre": persona.nombre, "comunidad": persona.comunidad,
            "microproyecto": persona.microproyecto, "activo": persona.activo,
        },
        "periodo_actual": actual.codigo if actual else None,
        "resumen": {
            "cuota_actual": next(
                (c for c in cuotas if c["periodo"] == (actual.codigo if actual else None)), None
            ),
            "adeudo_anterior": adeudo_anterior,
            "pendiente_semestre_actual": cuota_actual,
            "vencido": vencido,
            "total_pagado": dinero(
                sum((p["monto"] for p in pagos if not p["anulado"]), CERO)
            ),
            "saldo_a_favor": saldo_a_favor,
            "saldo_pendiente_total": dinero(adeudo_anterior + cuota_actual - saldo_a_favor),
            "proximo_vencimiento": (
                {"fecha": proxima["fecha_vencimiento"], "monto": proxima["pendiente"]}
                if proxima else None
            ),
        },
        "cuotas": cuotas,
        "obligaciones": obligaciones,
        "pagos": pagos,
        "ajustes": ajustes,
        "reportes": listar_reportes(session, integrante_id=integrante_id),
        "rifas": rifas,
    }


# --- Antecedentes fuera del padrón --------------------------------------------------


def listar_saldos_historicos(session: Session) -> list[dict[str, Any]]:
    codigos = dict(session.execute(select(Periodo.id, Periodo.codigo)).all())
    comunidades = dict(session.execute(select(Comunidad.id, Comunidad.nombre)).all())
    nombres = dict(session.execute(select(Integrante.id, Integrante.nombre)).all())
    return [
        {"id": s.id, "periodo": codigos.get(s.periodo_id), "nombre_origen": s.nombre_origen,
         "comunidad": comunidades.get(s.comunidad_id), "tipo": s.tipo, "monto": dinero(s.monto),
         "situacion": s.situacion, "nota": s.nota, "integrante_id": s.integrante_id,
         "integrante": nombres.get(s.integrante_id), "ligado_en": s.ligado_en,
         "pago_id": s.pago_id}
        for s in session.scalars(select(SaldoHistorico).order_by(SaldoHistorico.id))
    ]  # fmt: skip


def ligar_saldo_historico(
    session: Session, saldo_id: int, integrante_id: int, *, usuario_id: int
) -> SaldoHistorico:
    """Liga el antecedente a una persona. Un saldo a favor se vuelve pago histórico (sin
    caja); un adeudo solo queda ligado como dato, sin crear obligaciones."""
    saldo = session.scalar(
        select(SaldoHistorico).where(SaldoHistorico.id == saldo_id).with_for_update()
    )
    if saldo is None:
        raise NoEncontradoError("No existe el antecedente")
    if saldo.integrante_id is not None:
        raise ConflictoError("El antecedente ya está ligado")
    integrante(session, integrante_id)
    momento = ahora()
    saldo.integrante_id, saldo.ligado_por, saldo.ligado_en = integrante_id, usuario_id, momento
    if saldo.tipo == "A_FAVOR":
        pago = Pago(
            integrante_id=integrante_id, origen=OrigenPago.HISTORICO, monto=saldo.monto,
            periodo_recepcion_id=saldo.periodo_id, importacion_id=saldo.importacion_id,
            nota=f"Saldo a favor histórico ligado (antecedente {saldo.id})", creado_por=usuario_id,
        )  # fmt: skip
        session.add(pago)
        session.flush()
        saldo.pago_id = pago.id
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="LIGAR_SALDO_HISTORICO",
        entidad="saldos_historicos", entidad_id=saldo.id,
        despues={"integrante_id": integrante_id, "pago_id": saldo.pago_id},
    )  # fmt: skip
    return saldo

