"""Cuenta de administración sin persona y fecha de corte. Datos ficticios."""

from datetime import date
from decimal import Decimal

import jwt
import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.auth.seguridad import leer_token
from app.models import IntegrantePeriodo, MovimientoPuntos, Periodo, TipoMovimiento, Usuario
from app.models.enums import CodigoTipo
from app.services.cuentas import crear_administracion
from app.services.errores import ConflictoError, ReglaDeNegocioError
from app.services.periodos import fijar_corte
from app.services.puntuacion import ajustar, registrar_actividad
from tests.test_api import SECRETO, client, como, login, lote, mundo  # noqa: F401

# ---------------------------------------------------------------- Administración


@pytest.fixture
def administracion(client, session):  # noqa: F811
    """Inicia sesión con la cuenta de administración, ya con contraseña definitiva."""
    _, temporal = crear_administracion(session, "Admin@Example.com")
    session.commit()
    sesion = login(client, "admin@example.com", temporal).json()
    assert sesion["debe_cambiar_password"] is True
    cambio = client.post(
        "/api/auth/cambiar-password",
        json={"password_actual": temporal, "password_nueva": "contrasena-administracion"},
        headers={"Authorization": f"Bearer {sesion['token']}"},
    )
    assert cambio.status_code == 200, cambio.text
    return {"Authorization": f"Bearer {cambio.json()['token']}"}


def test_la_cuenta_no_es_una_persona(client, mundo, administracion):  # noqa: F811
    yo = client.get("/api/auth/me", headers=administracion).json()
    assert yo["es_administracion"] is True
    assert yo["integrante"] is None
    assert yo["rol"] == "MESA"
    assert yo["alcance_puntos"] == "TODOS"
    assert yo["puede_administrar"] is True
    assert all(m["acceso"] == "EDICION" for m in yo["modulos"])

    # Ve a todas las personas y no aparece en la lista.
    listado = client.get("/api/integrantes", headers=administracion).json()
    assert {p["id"] for p in listado["elementos"]} == set(mundo.ids.values())


def test_la_cuenta_registra_y_queda_como_autora(client, mundo, administracion):  # noqa: F811
    respuesta = client.post(
        "/api/movimientos",
        json=lote(mundo, ("vol_pf", "BRIGADA_SIMPLE", 1)),
        headers=administracion,
    )
    assert respuesta.status_code == 201, respuesta.text
    historial = client.get(
        f"/api/integrantes/{mundo.ids['vol_pf']}/movimientos", headers=administracion
    ).json()
    assert historial["elementos"][0]["creado_por_nombre"] == "Administración del sistema"


def test_otras_personas_siguen_sin_poder_usarla(client, mundo, como):  # noqa: F811
    yo = client.get("/api/auth/me", headers=como("vol_pf")).json()
    assert yo["es_administracion"] is False
    assert yo["integrante"]["id"] == mundo.ids["vol_pf"]


def test_correo_repetido_o_invalido(session: Session, usuario: Usuario):
    with pytest.raises(ConflictoError):
        crear_administracion(session, usuario.email)
    with pytest.raises(ReglaDeNegocioError):
        crear_administracion(session, "sin-arroba")


def test_la_base_exige_coherencia(session: Session):
    session.add(Usuario(integrante_id=None, email="x@example.com", password_hash="x"))
    with pytest.raises(DBAPIError, match="ck_usuarios_administracion"):
        session.flush()


def test_token_alterado_se_rechaza():
    claims = {"sub": "1", "itg": 5, "rol": "MESA", "com": 1, "mp": None, "dcp": False,
              "adm": True, "iat": 1_900_000_000, "exp": 1_900_000_100}  # fmt: skip
    with pytest.raises(jwt.InvalidTokenError):
        leer_token(jwt.encode(claims, SECRETO, algorithm="HS256"), SECRETO)


# ---------------------------------------------------------------- Fecha de corte

CORTE = date(2026, 12, 1)


@pytest.fixture
def con_corte(session: Session, o26: Periodo) -> Periodo:
    return fijar_corte(session, "O26", CORTE, usuario_id=None)


def test_registro_hasta_la_fecha_de_corte(
    session: Session, con_corte, inscripcion: IntegrantePeriodo, usuario: Usuario
):
    for fecha in (CORTE, date(2026, 9, 12)):
        with pytest.raises(ReglaDeNegocioError, match="01/12/2026"):
            registrar_actividad(
                session, inscripcion.id, CodigoTipo.BRIGADA_SIMPLE, 1,
                fecha=fecha, usuario_id=usuario.id,
            )  # fmt: skip
    movimiento = registrar_actividad(
        session, inscripcion.id, CodigoTipo.BRIGADA_SIMPLE, 1,
        fecha=date(2026, 12, 2), usuario_id=usuario.id,
    )  # fmt: skip
    assert movimiento.puntos == Decimal("0.70")
    # Las correcciones no llevan fecha de actividad y siguen permitidas.
    ajustar(
        session, inscripcion.id, CodigoTipo.AJUSTE_PUNTOS, Decimal("1"),
        motivo="Corrección ficticia", usuario_id=usuario.id,
    )  # fmt: skip


def test_la_base_tambien_bloquea_el_corte(
    session: Session, con_corte, inscripcion: IntegrantePeriodo, usuario: Usuario
):
    tipo = session.scalars(
        select(TipoMovimiento).where(TipoMovimiento.codigo == "BRIGADA_SIMPLE")
    ).one()
    session.add(
        MovimientoPuntos(
            integrante_periodo_id=inscripcion.id,
            tipo_id=tipo.id,
            clase="REGISTRO",
            cantidad=Decimal(1),
            peso_aplicado=Decimal("0.7"),
            fecha_actividad=CORTE,
            creado_por=usuario.id,
        )
    )
    with pytest.raises(DBAPIError, match="fecha de corte"):
        session.flush()


def test_el_corte_llega_al_catalogo(client, session, como):  # noqa: F811
    assert client.get("/api/catalogos", headers=como("vol_pf")).json()["fecha_corte"] is None
    fijar_corte(session, "O26", CORTE, usuario_id=None)
    session.commit()
    assert client.get("/api/catalogos", headers=como("vol_pf")).json()["fecha_corte"] == (
        "2026-12-01"
    )


def test_errores_al_fijar_el_corte(session: Session, o26: Periodo):
    with pytest.raises(ReglaDeNegocioError, match="no existe"):
        fijar_corte(session, "P99", CORTE, usuario_id=None)
    if o26.fecha_inicio:
        with pytest.raises(ReglaDeNegocioError, match="anterior al inicio"):
            fijar_corte(session, "O26", date(2000, 1, 1), usuario_id=None)
