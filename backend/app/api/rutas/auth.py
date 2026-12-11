from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencias import get_session, get_settings, sesion_actual
from app.auth.limite import limite_login
from app.auth.permisos import (
    ALCANCE_PUNTOS,
    MODULOS,
    acceso,
    modulo_inicial,
    puede_administrar,
)
from app.auth.seguridad import Sesion, crear_token
from app.core.config import Settings
from app.models import Comunidad, Integrante, Microproyecto, Usuario
from app.schemas.auth import CambioPassword, Login, ModuloAcceso, PersonaSesion, Token, Yo
from app.schemas.comun import Mensaje
from app.services.cuentas import autenticar, cambiar_password, normalizar_correo

router = APIRouter(prefix="/auth", tags=["Sesión"])


def _token(sesion: Sesion, settings: Settings) -> Token:
    assert settings.jwt_secret is not None
    token, expira = crear_token(sesion, settings.jwt_secret.get_secret_value())
    return Token(token=token, expira_en=expira, debe_cambiar_password=sesion.debe_cambiar_password)


@router.post(
    "/login",
    response_model=Token,
    responses={401: {"model": Mensaje}, 429: {"model": Mensaje}},
)
def login(
    datos: Login,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Token:
    """El rol, la comunidad y el microproyecto quedan fijos durante la sesión (4 horas)."""
    clave = normalizar_correo(datos.email)
    if limite_login.bloqueado(clave):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Demasiados intentos fallidos. Espera 15 minutos.",
        )
    sesion = autenticar(session, clave, datos.password)
    if sesion is None:
        limite_login.registrar_fallo(clave)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Correo o contraseña incorrectos")
    limite_login.limpiar(clave)
    return _token(sesion, settings)


@router.get("/me", response_model=Yo)
def yo(sesion: Sesion = Depends(sesion_actual), session: Session = Depends(get_session)) -> Yo:
    """Datos para armar el menú. El rol viene de la sesión; los nombres, de la base."""
    email, nombre, comunidad = session.execute(
        select(Usuario.email, Integrante.nombre, Comunidad.nombre)
        .join(Integrante, Integrante.id == Usuario.integrante_id)
        .join(Comunidad, Comunidad.id == Integrante.comunidad_id)
        .where(Usuario.id == sesion.usuario_id)
    ).one()
    microproyecto = (
        session.scalar(
            select(Microproyecto.codigo).where(Microproyecto.id == sesion.microproyecto_id)
        )
        if sesion.microproyecto_id
        else None
    )
    return Yo(
        usuario_id=sesion.usuario_id,
        email=email,
        integrante=PersonaSesion(
            id=sesion.integrante_id,
            nombre=nombre,
            comunidad=comunidad,
            microproyecto=microproyecto,
        ),
        rol=sesion.rol,
        alcance_puntos=ALCANCE_PUNTOS[sesion.rol],
        puede_administrar=puede_administrar(sesion.rol),
        modulos=[
            ModuloAcceso(
                codigo=m.codigo,
                nombre=m.nombre,
                descripcion=m.descripcion,
                disponible=m.disponible,
                acceso=acceso(sesion.rol, m.codigo),
            )
            for m in MODULOS
        ],
        modulo_inicial=modulo_inicial(sesion.rol),
        debe_cambiar_password=sesion.debe_cambiar_password,
        sesion_expira_en=sesion.expira_en,
    )


@router.post("/cambiar-password", response_model=Token, responses={422: {"model": Mensaje}})
def cambiar_mi_password(
    datos: CambioPassword,
    sesion: Sesion = Depends(sesion_actual),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Token:
    """Devuelve una sesión nueva, ya sin la restricción de contraseña temporal."""
    cambiar_password(session, sesion.usuario_id, datos.password_actual, datos.password_nueva)
    session.commit()
    nueva = Sesion(
        usuario_id=sesion.usuario_id,
        integrante_id=sesion.integrante_id,
        rol=sesion.rol,
        comunidad_id=sesion.comunidad_id,
        microproyecto_id=sesion.microproyecto_id,
        debe_cambiar_password=False,
    )
    return _token(nueva, settings)
