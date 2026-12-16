"""Restricciones de la base del presupuesto (migración 0006) y regresión de voluntariado.
Datos ficticios."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AperturaCaja,
    Comunidad,
    ComunidadMicroproyecto,
    Fondo,
    FondoResponsable,
    Importacion,
    Microproyecto,
    Periodo,
    PresupuestoSemestral,
    VencimientoCuota,
)
from app.services.consultas import resolver_periodo
from app.services.errores import ReglaDeNegocioError
from app.services.periodos import cerrar_periodo
from tests.test_api import client, como, login, mundo  # noqa: F401


def _id(session: Session, modelo, columna, valor) -> int:
    return session.scalars(select(modelo.id).where(columna == valor)).one()


def _falla(session: Session, objeto, error=IntegrityError) -> None:
    with pytest.raises(error):
        with session.begin_nested():
            session.add(objeto)
            session.flush()


def test_combinaciones_iniciales(session: Session):
    filas = session.execute(
        select(Comunidad.nombre, Microproyecto.codigo)
        .join(ComunidadMicroproyecto, ComunidadMicroproyecto.comunidad_id == Comunidad.id)
        .join(Microproyecto, Microproyecto.id == ComunidadMicroproyecto.microproyecto_id)
    ).all()
    assert sorted(filas) == sorted([
        ("Saucillo", "PDC"), ("Saucillo", "DIA"), ("Saucillo", "TFE"),
        ("Plomosas", "PDC"), ("Plomosas", "DIA"), ("Plomosas", "TFE"), ("Plomosas", "FAP"),
        ("Huehuetlilla", "PDC"), ("Huehuetlilla", "FAP"), ("Huehuetlilla", "TFE"),
    ])  # fmt: skip


def test_fondos_solo_de_combinaciones_existentes(session: Session):
    saucillo = _id(session, Comunidad, Comunidad.nombre, "Saucillo")
    fap = _id(session, Microproyecto, Microproyecto.codigo, "FAP")
    dia = _id(session, Microproyecto, Microproyecto.codigo, "DIA")
    _falla(session, Fondo(comunidad_id=saucillo, microproyecto_id=fap, tipo="MICROPROYECTO"))
    _falla(session, Fondo(comunidad_id=saucillo, microproyecto_id=dia, tipo="GENERAL"))
    session.add(Fondo(comunidad_id=saucillo, tipo="GENERAL"))
    session.flush()
    _falla(session, Fondo(comunidad_id=saucillo, tipo="GENERAL"))  # Un general por comunidad.


def _presupuesto(session: Session, periodo_id: int) -> PresupuestoSemestral:
    p = PresupuestoSemestral(
        periodo_id=periodo_id, cuota_total=Decimal("2800"), num_parcialidades=4,
        cupo_minimo=6, capacidad_habitual=13,
    )  # fmt: skip
    session.add(p)
    session.flush()
    return p


def test_configuracion_exige_presupuesto_y_valores_validos(session: Session, o26: Periodo, usuario):
    _falla(session, VencimientoCuota(periodo_id=o26.id, numero=1, fecha_limite=date(2026, 8, 31), monto=1))
    _presupuesto(session, o26.id)
    session.add(VencimientoCuota(periodo_id=o26.id, numero=1, fecha_limite=date(2026, 8, 31), monto=1))
    session.flush()
    _falla(session, VencimientoCuota(periodo_id=o26.id, numero=1, fecha_limite=date(2026, 9, 1), monto=1))
    _falla(session, VencimientoCuota(periodo_id=o26.id, numero=2, fecha_limite=date(2026, 9, 1), monto=0))
    # El desglose del saldo inicial va completo y cuadra, o no va.
    _falla(session, AperturaCaja(
        periodo_id=o26.id, saldo_general_inicial=100, saldo_central=60, referencia="x",
        confirmado_por=usuario.id,
    ))  # fmt: skip
    _falla(session, AperturaCaja(
        periodo_id=o26.id, saldo_general_inicial=100, saldo_central=60, saldo_custodia=30,
        referencia="x", confirmado_por=usuario.id,
    ))  # fmt: skip
    session.add(AperturaCaja(
        periodo_id=o26.id, saldo_general_inicial=100, saldo_central=60, saldo_custodia=40,
        referencia="Conciliación ficticia", confirmado_por=usuario.id,
    ))  # fmt: skip
    session.flush()


def test_responsable_no_se_repite_en_el_mismo_tiempo(session: Session, persona):
    plomosas = _id(session, Comunidad, Comunidad.nombre, "Plomosas")
    fondo = Fondo(comunidad_id=plomosas, tipo="GENERAL")
    session.add(fondo)
    session.flush()
    session.add(FondoResponsable(fondo_id=fondo.id, integrante_id=persona.id))
    session.flush()
    _falla(session, FondoResponsable(fondo_id=fondo.id, integrante_id=persona.id), DBAPIError)


def test_importaciones_de_presupuesto_no_bloquean_las_de_puntos(session: Session, o26: Periodo):
    def carga(tipo: str) -> Importacion:
        return Importacion(
            periodo_id=o26.id, tipo=tipo, commit_sha="prueba", checksum_sha256="0" * 64,
            estado="COMPLETADA", filas_leidas=1, reporte={},
        )  # fmt: skip

    session.add_all([carga("PRESUPUESTO"), carga("PRESUPUESTO"), carga("PUNTOS")])
    session.flush()
    _falla(session, carga("PUNTOS"))


def test_cerrar_periodo_conserva_la_consulta(session: Session, o26: Periodo):
    cerrar_periodo(session, "O26", usuario_id=None)
    assert o26.estado == "CERRADO"
    # Sin periodo abierto, las consultas usan el último cerrado.
    assert resolver_periodo(session, None).codigo == "O26"
    with pytest.raises(ReglaDeNegocioError):
        cerrar_periodo(session, "O26", usuario_id=None)
    with pytest.raises(ReglaDeNegocioError):
        cerrar_periodo(session, "P30", usuario_id=None)


def test_cerrar_periodo_por_la_api(client, session, mundo, como):  # noqa: F811
    cerrar_periodo(session, "O26", usuario_id=None)
    session.commit()
    respuesta = client.get("/api/integrantes", headers=como("mesa"))
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["periodo"] == "O26"
    catalogos = client.get("/api/catalogos", headers=como("mesa")).json()
    assert catalogos["periodo_abierto"] is None
    assert session.scalar(select(func.count()).select_from(Fondo)) == 0

