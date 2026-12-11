"""Comprueba que PostgreSQL rechace cambios inválidos aunque no pasen por los servicios."""

from datetime import UTC, date, datetime
from decimal import Decimal as D

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

from app.models import (
    Importacion,
    IntegranteRol,
    IntegrantePeriodo,
    MovimientoPuntos,
    Periodo,
    ReglaPuntuacion,
    Rol,
    TipoMovimiento,
    Usuario,
)
from app.models.enums import CodigoTipo
from app.services.puntuacion import registrar_actividad


def rechaza(session, *objetos, error=DBAPIError, match=None):
    with pytest.raises(error, match=match), session.begin_nested():
        session.add_all(objetos)
        session.flush()


def tipo_id(session, codigo):
    return session.scalars(
        select(TipoMovimiento.id).where(TipoMovimiento.codigo == codigo)
    ).one()


@pytest.fixture
def movimiento(session, inscripcion, usuario):
    def _crear(**cambios):
        valores = {
            "integrante_periodo_id": inscripcion.id,
            "tipo_id": tipo_id(session, "BRIGADA_SIMPLE"),
            "clase": "REGISTRO",
            "cantidad": D("1"),
            "peso_aplicado": D("0.7"),
            "fecha_actividad": date(2026, 9, 12),
            "creado_por": usuario.id,
        }
        return MovimientoPuntos(**(valores | cambios))

    return _crear


@pytest.mark.parametrize(
    "tabla",
    [
        "movimientos_puntos",
        "cortes_importados",
        "auditoria",
        "integrante_periodos",
        "lotes_movimientos",
    ],
)
@pytest.mark.parametrize("accion", ["UPDATE", "DELETE", "TRUNCATE"])
def test_la_app_no_puede_alterar_el_historial(session, tabla, accion):
    puede = session.scalar(
        text("SELECT has_table_privilege(current_user, :tabla, :accion)"),
        {"tabla": tabla, "accion": accion},
    )
    assert puede is False


def test_la_app_no_puede_borrar_en_ninguna_tabla(session):
    con_borrado = session.scalars(
        text("""
            SELECT tablename FROM pg_tables
            WHERE schemaname = 'public'
              AND has_table_privilege(current_user, format('%I.%I', schemaname, tablename),
                                      'DELETE, TRUNCATE')
        """)
    ).all()
    assert con_borrado == []


def test_editar_un_movimiento_da_error_de_permisos(session, inscripcion, usuario):
    registrar_actividad(
        session,
        inscripcion.id,
        CodigoTipo.BRIGADA_SIMPLE,
        1,
        fecha=date(2026, 9, 12),
        usuario_id=usuario.id,
    )
    with pytest.raises(ProgrammingError, match="permission denied"), session.begin_nested():
        session.execute(text("UPDATE movimientos_puntos SET cantidad = 5"))


@pytest.mark.parametrize(
    "cambios",
    [
        {"cantidad": D("0")},
        {"cantidad": D("-1")},
        {"cantidad": D("0.5")},
        {"cantidad": D("NaN")},
        {"fecha_actividad": None},
        {"clase": "AJUSTE"},  # sin motivo
        {"clase": "AJUSTE", "motivo": "  "},
        {"clase": "REVERSO", "motivo": "x", "cantidad": D("-1")},  # sin revierte_id
        {"clase": "OTRA", "motivo": "x"},
    ],
)
def test_rechaza_movimientos_invalidos(session, movimiento, cambios):
    rechaza(session, movimiento(**cambios))


def test_ajuste_de_puntos_no_puede_ser_un_registro(session, movimiento):
    rechaza(
        session,
        movimiento(tipo_id=tipo_id(session, "AJUSTE_PUNTOS")),
        match="solo se usa en correcciones",
    )


@pytest.mark.parametrize(
    "cambios", [{"cantidad": D("-2")}, {"peso_aplicado": D("1.3")}, {"tipo": "BRIGADA_DOBLE"}]
)
def test_el_reverso_debe_corresponder_al_original(session, movimiento, cambios):
    original = movimiento()
    session.add(original)
    session.flush()
    valores = {
        "clase": "REVERSO",
        "cantidad": D("-1"),
        "motivo": "Prueba",
        "revierte_id": original.id,
    } | cambios
    if codigo := valores.pop("tipo", None):
        valores["tipo_id"] = tipo_id(session, codigo)
    rechaza(session, movimiento(**valores), match="no corresponde")


def test_rechaza_movimientos_en_un_periodo_cerrado(session, movimiento, o26):
    o26.estado = "CERRADO"
    session.flush()
    rechaza(session, movimiento(), match="no está abierto")


def test_una_persona_solo_tiene_un_rol_a_la_vez(session, persona):
    mesa_id = session.scalars(select(Rol.id).where(Rol.codigo == "MESA")).one()
    rechaza(
        session,
        IntegranteRol(integrante_id=persona.id, rol_id=mesa_id, desde=datetime.now(UTC)),
        error=IntegrityError,
        match="ex_un_rol_a_la_vez",
    )


def test_solo_hay_un_periodo_abierto(session):
    rechaza(
        session,
        Periodo(temporada="P", anio=2027, estado="ABIERTO"),
        match="uq_periodos_un_abierto",
    )


@pytest.mark.parametrize(("temporada", "anio"), [("X", 2027), ("P", 1999), ("O", 2026)])
def test_rechaza_periodos_invalidos_o_repetidos(session, temporada, anio):
    rechaza(session, Periodo(temporada=temporada, anio=anio), error=IntegrityError)


def test_una_persona_no_se_inscribe_dos_veces(session, inscripcion):
    rechaza(
        session,
        IntegrantePeriodo(
            integrante_id=inscripcion.integrante_id,
            periodo_id=inscripcion.periodo_id,
            puntos_iniciales=D("16"),
            origen="NUEVO",
        ),
        error=IntegrityError,
    )


def test_una_cuenta_requiere_correo_en_minusculas(session, persona):
    rechaza(
        session,
        Usuario(integrante_id=persona.id, email="Mayus@example.com", password_hash="x"),
        error=IntegrityError,
    )


def test_solo_una_importacion_completada_por_periodo(session, o26):
    def importacion(estado):
        return Importacion(
            periodo_id=o26.id,
            commit_sha="ficticio",
            checksum_sha256="a" * 64,
            estado=estado,
            filas_leidas=0,
            reporte={},
        )

    session.add_all([importacion("FALLIDA"), importacion("FALLIDA"), importacion("COMPLETADA")])
    session.flush()
    rechaza(session, importacion("COMPLETADA"), match="uq_importaciones_completada")


def test_datos_iniciales(session, o26):
    assert set(session.scalars(select(Rol.codigo))) == {
        "MESA",
        "COORDINADOR",
        "COORDINADOR_FAP",
        "COORDINADOR_COMUNIDAD",
        "VOLUNTARIADO",
    }
    pesos = dict(
        session.execute(
            select(TipoMovimiento.codigo, ReglaPuntuacion.puntos_por_unidad)
            .join(ReglaPuntuacion, ReglaPuntuacion.tipo_id == TipoMovimiento.id)
            .where(ReglaPuntuacion.periodo_id == o26.id)
        )
        .all()
    )
    assert pesos == {
        "BRIGADA_SIMPLE": D("0.70"),
        "BRIGADA_DOBLE": D("1.30"),
        "EVENTO_RECAUDACION": D("0.20"),
        "AUSENCIA_SIMPLE": D("-0.70"),
        "AUSENCIA_DOBLE": D("-1.30"),
        "AUSENCIA_EVENTO": D("-0.20"),
        "FASE_CONTACTO": D("0.75"),
        "AJUSTE_PUNTOS": D("1.00"),
    }
