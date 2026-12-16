"""Reglas de la base de la migración 0008, con datos ficticios: parcialidades versionadas,
revisiones, salidas (precio confirmado y excepción de cupo), un pago por salida y supuestos
solo en la demo."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Actividad,
    AsignacionGasto,
    Comunidad,
    Gasto,
    MovimientoCaja,
    Periodo,
    PresupuestoSemestral,
    RevisionPresupuesto,
    SalidaBrigada,
    SupuestoProyeccion,
    TarifaTransporte,
    Usuario,
    VencimientoCuota,
)


def _confirmar(session: Session) -> None:
    session.flush()
    session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    session.execute(text("SET CONSTRAINTS ALL DEFERRED"))


def _falla(session: Session, *objetos) -> None:
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add_all(objetos)
            _confirmar(session)


@pytest.fixture
def presupuesto(session: Session, o26: Periodo) -> PresupuestoSemestral:
    p = PresupuestoSemestral(
        periodo_id=o26.id, cuota_total=Decimal("2401"), num_parcialidades=1,
        cupo_minimo=6, capacidad_habitual=13,
    )  # fmt: skip
    session.add(p)
    session.flush()
    return p


@pytest.fixture
def salida(session: Session, presupuesto: PresupuestoSemestral) -> SalidaBrigada:
    comunidad_id = session.scalar(select(Comunidad.id).where(Comunidad.nombre == "Plomosas"))
    tarifa = TarifaTransporte(
        periodo_id=presupuesto.periodo_id, comunidad_id=comunidad_id, tipo_brigada="SIMPLE",
        plazas=13, monto=Decimal("5000"), incluye_iva=True,
    )  # fmt: skip
    actividad = Actividad(
        periodo_id=presupuesto.periodo_id, tipo="BRIGADA", nombre="Brigada ficticia",
        fecha_inicio=date(2026, 9, 12), fecha_fin=date(2026, 9, 12),
    )  # fmt: skip
    session.add_all([tarifa, actividad])
    session.flush()
    s = SalidaBrigada(
        actividad_id=actividad.id, comunidad_id=comunidad_id, tipo_brigada="SIMPLE", plazas=13,
        fecha_salida=date(2026, 9, 12), fecha_regreso=date(2026, 9, 12), tarifa_id=tarifa.id,
        costo_previsto=Decimal("5000"), estado="REALIZADA", participantes=9,
        costo_real=Decimal("5000"),
    )  # fmt: skip
    session.add(s)
    session.flush()
    return s


def test_una_sola_parcialidad_vigente_por_numero_y_fecha(session, presupuesto):
    datos = {"periodo_id": presupuesto.periodo_id, "numero": 1, "monto": Decimal("2401")}
    primera = VencimientoCuota(**datos, fecha_limite=date(2026, 8, 31))
    session.add(primera)
    session.flush()
    _falla(session, VencimientoCuota(**datos, fecha_limite=date(2026, 9, 1)))
    _falla(session, VencimientoCuota(**{**datos, "numero": 2}, fecha_limite=date(2026, 8, 31)))
    primera.reemplazado_en = datetime.now(UTC)
    session.add(VencimientoCuota(**datos, fecha_limite=date(2026, 9, 1), version=2))
    _confirmar(session)


def test_revision_sin_motivo_solo_al_aprobar(session, presupuesto):
    base = {"periodo_id": presupuesto.periodo_id, "linea_base": {"cifras": {}}}
    session.add(RevisionPresupuesto(**base, numero=1, tipo="APROBACION"))
    session.flush()
    _falla(session, RevisionPresupuesto(**base, numero=2, tipo="REVISION", motivo=" "))
    _falla(session, RevisionPresupuesto(**base, numero=1, tipo="REVISION", motivo="Repetida"))


def test_excepcion_de_cupo_y_precio_completos(session, salida, usuario: Usuario):
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            salida.excepcion_cupo_motivo = "Sin autor"
            session.flush()
    session.refresh(salida)
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            salida.precio_confirmado_en = datetime.now(UTC)
            session.flush()
    session.refresh(salida)
    salida.excepcion_cupo_motivo = "Autorizada"
    salida.excepcion_cupo_por = usuario.id
    session.flush()


def _pagar(session: Session, salida: SalidaBrigada, usuario: Usuario) -> Gasto:
    gasto = Gasto(categoria="TRANSPORTE", monto=Decimal("5000"), fecha=date(2026, 9, 14),
                  descripcion="Transporte ficticio", creado_por=usuario.id)
    session.add(gasto)
    session.flush()
    session.add_all([
        AsignacionGasto(gasto_id=gasto.id, monto=Decimal("5000"), salida_brigada_id=salida.id),
        MovimientoCaja(fecha=date(2026, 9, 14), tipo="EGRESO", monto=Decimal("5000"),
                       cuenta="CENTRAL", gasto_id=gasto.id, creado_por=usuario.id),
    ])
    _confirmar(session)
    return gasto


def test_un_solo_pago_de_transporte_por_salida(session, salida, usuario: Usuario):
    primero = _pagar(session, salida, usuario)
    with pytest.raises(IntegrityError, match="ya tiene un pago"):
        with session.begin_nested():
            _pagar(session, salida, usuario)
    # Anulado el primero, la salida se puede pagar otra vez.
    primero.anulado_en = datetime.now(UTC)
    primero.anulado_por = usuario.id
    primero.motivo_anulacion = "Pago duplicado por error"
    session.flush()
    _pagar(session, salida, usuario)


def test_supuestos_solo_en_la_demo(session, presupuesto):
    datos = {"periodo_id": presupuesto.periodo_id, "codigo": "RECURSOS", "nombre": "Recursos",
             "monto": Decimal("150000")}
    _falla(session, SupuestoProyeccion(**datos))
    session.execute(text("SELECT set_config('enlace.entorno', 'demo', true)"))
    _falla(session, SupuestoProyeccion(**datos, simulado=False))
    session.add(SupuestoProyeccion(**datos))
    session.flush()
