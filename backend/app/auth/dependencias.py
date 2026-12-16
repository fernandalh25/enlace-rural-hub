from collections.abc import Callable, Iterator
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth.permisos import Acceso, puede, puede_administrar, puede_administrar_finanzas
from app.auth.seguridad import Sesion, leer_token
from app.core.config import Settings
from app.db.session import nueva_sesion

_bearer = HTTPBearer(auto_error=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_session() -> Iterator[Session]:
    with nueva_sesion() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise


def sesion_actual(
    credenciales: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> Sesion:
    no_autenticado = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Inicia sesión para continuar",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credenciales is None or settings.jwt_secret is None:
        raise no_autenticado
    try:
        return leer_token(credenciales.credentials, settings.jwt_secret.get_secret_value())
    except jwt.InvalidTokenError:
        raise no_autenticado from None


def sesion_activa(sesion: Sesion = Depends(sesion_actual)) -> Sesion:
    """Bloquea todo, excepto /me y el cambio de contraseña, hasta cambiar la temporal."""
    if sesion.debe_cambiar_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Debes cambiar tu contraseña temporal")
    return sesion


def requiere(modulo: str, nivel: Acceso) -> Callable[[Sesion], Sesion]:
    def _verificar(sesion: Sesion = Depends(sesion_activa)) -> Sesion:
        if not puede(sesion.rol, modulo, nivel):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Tu rol no tiene permiso para esto")
        return sesion

    return _verificar


def solo_administracion(sesion: Sesion = Depends(sesion_activa)) -> Sesion:
    if not puede_administrar(sesion.rol):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Solo Mesa puede hacer esto")
    return sesion


def finanzas(sesion: Sesion = Depends(sesion_activa)) -> Sesion:
    """Administración del presupuesto: solo Mesa. Coordinación y voluntariado usan las
    rutas de /api/finanzas, que solo muestran lo propio y los fondos a su cargo."""
    if not puede_administrar_finanzas(sesion.rol):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Solo Mesa administra las finanzas")
    return sesion


lectura_voluntariado = requiere("VOLUNTARIADO", Acceso.LECTURA)
edicion_voluntariado = requiere("VOLUNTARIADO", Acceso.EDICION)
