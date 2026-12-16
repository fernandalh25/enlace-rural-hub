"""Reglas de la base para los movimientos financieros (migración 0007). Datos ficticios.

Las reglas diferidas corren al confirmar; aquí se fuerzan con SET CONSTRAINTS ALL
IMMEDIATE porque cada prueba se revierte sin confirmar.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.models import (
    AjusteFinanciero,
    AplicacionPago,
    AsignacionGasto,
    Comunidad,
    CuotaAsignada,
    Fondo,
    FondoPeriodo,
    Gasto,
    Importacion,
    Integrante,
    MovimientoCaja,
    Obligacion,
    Pago,
    Periodo,
    PresupuestoSemestral,
    Rifa,
    RifaParticipacion,
    Usuario,
    saldos_obligaciones,
    saldos_pagos,
)


def _confirmar(session: Session) -> None:
    """Corre las reglas diferidas como si la transacción se confirmara."""
    session.flush()
    session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    session.execute(text("SET CONSTRAINTS ALL DEFERRED"))


def _falla(session: Session, *objetos, error=IntegrityError) -> None:
    with pytest.raises(error):
        with session.begin_nested():
            session.add_all(objetos)
            _confirmar(session)


@pytest.fixture
def presupuesto(session: Session, o26: Periodo) -> PresupuestoSemestral:
    p = PresupuestoSemestral(
        periodo_id=o26.id, cuota_total=Decimal("2401"), num_parcialidades=4,
        cupo_minimo=6, capacidad_habitual=13,
    )  # fmt: skip
    session.add(p)
    session.flush()
    return p


@pytest.fixture
def importacion(session: Session, o26: Periodo) -> Importacion:
    i = Importacion(
        periodo_id=o26.id, tipo="CUOTAS", commit_sha="prueba", checksum_sha256="0" * 64,
        estado="COMPLETADA", filas_leidas=1, reporte={},
    )  # fmt: skip
    session.add(i)
    session.flush()
    return i


@pytest.fixture
def cuota(
    session: Session, presupuesto: PresupuestoSemestral, persona: Integrante
) -> CuotaAsignada:
    c = CuotaAsignada(
        integrante_id=persona.id, periodo_id=presupuesto.periodo_id, tipo="ORDINARIA",
        monto=Decimal("2401"),
    )  # fmt: skip
    session.add(c)
    session.flush()
    return c


@pytest.fixture
def obligaciones(session: Session, cuota: CuotaAsignada) -> list[Obligacion]:
    filas = [
        Obligacion(
            integrante_id=cuota.integrante_id, periodo_id=cuota.periodo_id,
            cuota_asignada_id=cuota.id, numero=n, monto=Decimal(m),
        )  # fmt: skip
        for n, m in enumerate(["600", "600", "600", "601"], start=1)
    ]
    session.add_all(filas)
    session.flush()
    return filas


@pytest.fixture
def historico(
    session: Session, persona: Integrante, importacion: Importacion, o26: Periodo
) -> Callable[..., Pago]:
    def _pago(monto: str, numero: int = 1) -> Pago:
        p = Pago(
            integrante_id=persona.id, origen="HISTORICO", monto=Decimal(monto),
            periodo_recepcion_id=o26.id, numero_origen=numero, importacion_id=importacion.id,
        )  # fmt: skip
        session.add(p)
        session.flush()
        return p

    return _pago


def _aplicar(pago: Pago, obligacion: Obligacion, monto: str, importacion_id: int):
    return AplicacionPago(
        integrante_id=pago.integrante_id, pago_id=pago.id, obligacion_id=obligacion.id,
        monto=Decimal(monto), importacion_id=importacion_id,
    )  # fmt: skip


def _pendientes(session: Session, integrante_id: int) -> list[Decimal]:
    return list(
        session.scalars(
            select(saldos_obligaciones.c.pendiente)
            .where(saldos_obligaciones.c.integrante_id == integrante_id)
            .order_by(saldos_obligaciones.c.numero)
        )
    )


# ----------------------------------------------------------- Saldos y aplicaciones


def test_saldos_calculados(session, obligaciones, historico, importacion):
    pago = historico("1801")
    for o, m in zip(obligaciones[:3], ["600", "600", "600"], strict=True):
        session.add(_aplicar(pago, o, m, importacion.id))
    _confirmar(session)
    assert _pendientes(session, pago.integrante_id) == [0, 0, 0, Decimal("601")]
    disponible = session.scalar(
        select(saldos_pagos.c.disponible).where(saldos_pagos.c.pago_id == pago.id)
    )
    assert disponible == Decimal("1")  # saldo a favor, no aplicado


def test_no_se_paga_de_mas(session, obligaciones, historico, importacion):
    pago = historico("2401")
    _falla(session, _aplicar(pago, obligaciones[0], "650", importacion.id))


def test_no_se_aplica_mas_que_el_pago(session, obligaciones, historico, importacion):
    pago = historico("600")
    session.add(_aplicar(pago, obligaciones[0], "600", importacion.id))
    _confirmar(session)
    _falla(session, _aplicar(pago, obligaciones[1], "1", importacion.id))


def test_aplicacion_de_otra_persona(session, obligaciones, crear, importacion, o26):
    otra = crear("Persona Ficticia Dos")
    pago = Pago(
        integrante_id=otra.id, origen="HISTORICO", monto=Decimal("600"),
        periodo_recepcion_id=o26.id, numero_origen=1, importacion_id=importacion.id,
    )  # fmt: skip
    session.add(pago)
    session.flush()
    aplicacion = AplicacionPago(
        integrante_id=otra.id, pago_id=pago.id, obligacion_id=obligaciones[0].id,
        monto=Decimal("600"), importacion_id=importacion.id,
    )  # fmt: skip
    _falla(session, aplicacion)


def test_pago_anulado_sin_aplicaciones(session, obligaciones, historico, importacion, usuario):
    pago = historico("600")
    session.add(_aplicar(pago, obligaciones[0], "600", importacion.id))
    _confirmar(session)
    with pytest.raises(IntegrityError), session.begin_nested():
        session.execute(
            update(Pago).where(Pago.id == pago.id).values(
                anulado_en=datetime.now(UTC), anulado_por=usuario.id, motivo_anulacion="Error",
            )  # fmt: skip
        )
        _confirmar(session)


# ------------------------------------------------------------------ Ajustes


def test_redondeo_liquida(session, obligaciones, historico, importacion):
    pago = historico("2400")
    for o, m in zip(obligaciones, ["600", "600", "600", "600"], strict=True):
        session.add(_aplicar(pago, o, m, importacion.id))
    _confirmar(session)
    session.add(
        AjusteFinanciero(
            integrante_id=pago.integrante_id, obligacion_id=obligaciones[3].id,
            tipo="REDONDEO", monto=Decimal("-1"), saldo_anterior=Decimal("1"),
            saldo_posterior=Decimal("0"), motivo="Ajuste autorizado", importacion_id=importacion.id,
        )  # fmt: skip
    )
    _confirmar(session)
    assert _pendientes(session, pago.integrante_id) == [0, 0, 0, 0]
    # El redondeo no es ingreso: el pago sigue siendo de 2,244 y sin movimiento de caja.
    assert session.scalar(select(MovimientoCaja.id)) is None


def test_ajuste_con_saldo_anterior_incorrecto(session, obligaciones, usuario):
    ajuste = AjusteFinanciero(
        integrante_id=obligaciones[0].integrante_id, obligacion_id=obligaciones[0].id,
        tipo="CANCELACION", monto=Decimal("-500"), saldo_anterior=Decimal("500"),
        saldo_posterior=Decimal("0"), motivo="Cancelación", creado_por=usuario.id,
    )  # fmt: skip
    _falla(session, ajuste)


def test_cancelacion_manual(session, obligaciones, usuario):
    o = obligaciones[0]
    session.add(
        AjusteFinanciero(
            integrante_id=o.integrante_id, obligacion_id=o.id, tipo="CANCELACION",
            monto=Decimal("-600"), saldo_anterior=Decimal("600"), saldo_posterior=Decimal("0"),
            motivo="Acuerdo de Mesa", creado_por=usuario.id,
        )  # fmt: skip
    )
    _confirmar(session)
    assert _pendientes(session, o.integrante_id)[0] == 0
    # La cancelación deja el saldo en cero y requiere quién la hizo o la carga que la trae.
    _falla(
        session,
        AjusteFinanciero(
            integrante_id=o.integrante_id, obligacion_id=obligaciones[1].id, tipo="CANCELACION",
            monto=Decimal("-100"), saldo_anterior=Decimal("600"), saldo_posterior=Decimal("500"),
            motivo="Parcial", creado_por=usuario.id,
        ),
    )  # fmt: skip
    _falla(
        session,
        AjusteFinanciero(
            integrante_id=o.integrante_id, obligacion_id=obligaciones[1].id, tipo="CORRECCION",
            monto=Decimal("-61"), saldo_anterior=Decimal("600"), saldo_posterior=Decimal("539"),
            motivo="Sin responsable",
        ),
    )  # fmt: skip


def test_desactivar_no_cambia_saldos(session, obligaciones, persona):
    antes = _pendientes(session, persona.id)
    persona.activo = False
    session.flush()
    assert _pendientes(session, persona.id) == antes
    persona.activo = True
    session.flush()
    assert _pendientes(session, persona.id) == antes


def test_obligacion_de_otro_semestre(session, obligaciones, persona, usuario):
    """Un pago recibido en un semestre posterior liquida un adeudo de O26."""
    p27 = Periodo(temporada="P", anio=2027)
    session.add(p27)
    session.flush()
    pago = Pago(
        integrante_id=persona.id, origen="CAJA", monto=Decimal("600"), fecha=date(2027, 2, 1),
        periodo_recepcion_id=p27.id, creado_por=usuario.id,
    )  # fmt: skip
    session.add(pago)
    session.flush()
    session.add_all([
        MovimientoCaja(
            fecha=pago.fecha, periodo_id=p27.id, tipo="INGRESO", monto=pago.monto,
            cuenta="CENTRAL", pago_id=pago.id, creado_por=usuario.id,
        ),
        AplicacionPago(
            integrante_id=persona.id, pago_id=pago.id, obligacion_id=obligaciones[0].id,
            monto=Decimal("600"), creado_por=usuario.id,
        ),
    ])  # fmt: skip
    _confirmar(session)
    fila = session.execute(
        select(saldos_obligaciones.c.periodo_id, saldos_obligaciones.c.pendiente).where(
            saldos_obligaciones.c.obligacion_id == obligaciones[0].id
        )
    ).one()
    assert fila == (obligaciones[0].periodo_id, 0)  # conserva el periodo de origen


# --------------------------------------------------------------------- Caja


def test_pago_de_caja_necesita_movimiento(session, persona, usuario):
    pago = Pago(
        integrante_id=persona.id, origen="CAJA", monto=Decimal("600"), fecha=date(2026, 9, 1),
        creado_por=usuario.id,
    )  # fmt: skip
    _falla(session, pago)


def test_pago_historico_sin_movimiento(session, historico, usuario):
    pago = historico("600")
    movimiento = MovimientoCaja(
        fecha=date(2026, 9, 1), tipo="INGRESO", monto=pago.monto, cuenta="CENTRAL",
        pago_id=pago.id, creado_por=usuario.id,
    )  # fmt: skip
    _falla(session, movimiento)


def test_pago_historico_sin_fecha(session, persona, importacion, o26):
    _falla(
        session,
        Pago(
            integrante_id=persona.id, origen="HISTORICO", monto=Decimal("600"),
            fecha=date(2026, 9, 1), periodo_recepcion_id=o26.id, importacion_id=importacion.id,
        ),
    )  # fmt: skip


def test_gasto_asignado_completo(session, presupuesto, usuario):
    saucillo = session.scalars(select(Comunidad.id).where(Comunidad.nombre == "Saucillo")).one()
    fondo = Fondo(comunidad_id=saucillo, tipo="GENERAL")
    session.add(fondo)
    session.flush()
    fp = FondoPeriodo(fondo_id=fondo.id, periodo_id=presupuesto.periodo_id,
                      asignacion_nueva=Decimal("5000"))  # fmt: skip
    session.add(fp)
    session.flush()
    gasto = Gasto(
        categoria="PRESUPUESTO_COMUNIDAD", monto=Decimal("300"), fecha=date(2026, 10, 3),
        descripcion="Material", creado_por=usuario.id,
    )  # fmt: skip
    session.add(gasto)
    session.flush()
    def movimiento() -> MovimientoCaja:
        return MovimientoCaja(
            fecha=gasto.fecha, tipo="EGRESO", monto=gasto.monto, cuenta="CENTRAL",
            gasto_id=gasto.id, creado_por=usuario.id,
        )  # fmt: skip

    _falla(session, movimiento(), AsignacionGasto(gasto_id=gasto.id, monto=Decimal("200"),
                                                  fondo_periodo_id=fp.id))  # fmt: skip
    session.add_all([
        movimiento(),
        AsignacionGasto(gasto_id=gasto.id, monto=Decimal("300"), fondo_periodo_id=fp.id),
    ])  # fmt: skip
    _confirmar(session)


def test_reverso_copia_el_original(session, persona, usuario):
    pago = Pago(
        integrante_id=persona.id, origen="CAJA", monto=Decimal("600"), fecha=date(2026, 9, 1),
        creado_por=usuario.id,
    )  # fmt: skip
    session.add(pago)
    session.flush()
    original = MovimientoCaja(fecha=pago.fecha, tipo="INGRESO", monto=pago.monto,
                              cuenta="CENTRAL", pago_id=pago.id, creado_por=usuario.id)  # fmt: skip
    session.add(original)
    _confirmar(session)
    distinto = MovimientoCaja(fecha=pago.fecha, tipo="INGRESO", monto=Decimal("500"),
                              cuenta="CENTRAL", pago_id=pago.id, revierte_id=original.id,
                              creado_por=usuario.id)  # fmt: skip
    _falla(session, distinto)


# ------------------------------------------------------- Simulados y permisos


def test_simulado_solo_en_demo(session, persona, usuario):
    def pago() -> list:
        p = Pago(
            integrante_id=persona.id, origen="CAJA", monto=Decimal("600"),
            fecha=date(2026, 9, 1), creado_por=usuario.id, simulado=True,
        )  # fmt: skip
        return [p]

    _falla(session, *pago(), error=DBAPIError)
    with session.begin_nested():
        session.execute(text("SELECT set_config('enlace.entorno', 'demo', true)"))
        (p,) = pago()
        session.add(p)
        session.flush()
        session.add(MovimientoCaja(fecha=p.fecha, tipo="INGRESO", monto=p.monto,
                                   cuenta="CENTRAL", pago_id=p.id, creado_por=usuario.id,
                                   simulado=True))  # fmt: skip
        _confirmar(session)
    session.execute(text("SELECT set_config('enlace.entorno', '', true)"))


def test_sin_permiso_de_borrar(session, historico):
    historico("600")
    for tabla in ("pagos", "obligaciones", "ajustes_financieros", "movimientos_caja"):
        with pytest.raises(ProgrammingError), session.begin_nested():
            session.execute(text(f"DELETE FROM {tabla}"))


# ------------------------------------------------------ Presupuesto y rifas


def test_aprobacion_y_cierre_independientes(session, presupuesto):
    for valores in (
        {"estado": "APROBADO"},
        {"estado": "CERRADO", "aprobado_en": datetime.now(UTC)},
        {"estado_financiero": "CERRADO"},
    ):
        with pytest.raises(IntegrityError), session.begin_nested():
            session.execute(
                update(PresupuestoSemestral)
                .where(PresupuestoSemestral.id == presupuesto.id)
                .values(**valores)
            )
    # Se puede cerrar financieramente sin cambiar la aprobación, y al revés.
    session.execute(
        update(PresupuestoSemestral)
        .where(PresupuestoSemestral.id == presupuesto.id)
        .values(estado_financiero="CERRADO", cerrado_en=datetime.now(UTC))
    )


def test_rifa_cumplimiento_historico(session, presupuesto, persona, usuario: Usuario):
    rifa = Rifa(periodo_id=presupuesto.periodo_id, codigo="R01", nombre="Rifa",
                boletos_por_integrante=3, precio_boleto=Decimal("100"))  # fmt: skip
    session.add(rifa)
    session.flush()
    _falla(
        session,
        RifaParticipacion(rifa_id=rifa.id, integrante_id=persona.id, boletos_asignados=3,
                          cumplimiento_historico=True),
    )  # fmt: skip
    session.add(RifaParticipacion(rifa_id=rifa.id, integrante_id=persona.id,
                                  boletos_asignados=3, estado="CUMPLIDO",
                                  cumplimiento_historico=True))  # fmt: skip
    _confirmar(session)
    # Una rifa no crea obligaciones.
    assert session.scalar(select(Obligacion.id)) is None


def test_cuota_cero_y_especial(session, presupuesto, persona, crear):
    _falla(session, CuotaAsignada(integrante_id=persona.id, periodo_id=presupuesto.periodo_id,
                                  tipo="CUOTA_CERO", monto=Decimal("10")))  # fmt: skip
    _falla(session, CuotaAsignada(integrante_id=persona.id, periodo_id=presupuesto.periodo_id,
                                  tipo="ESPECIAL", monto=Decimal("1000")))  # fmt: skip
    session.add(CuotaAsignada(integrante_id=persona.id, periodo_id=presupuesto.periodo_id,
                              tipo="CUOTA_CERO", monto=Decimal("0")))  # fmt: skip
    session.flush()
