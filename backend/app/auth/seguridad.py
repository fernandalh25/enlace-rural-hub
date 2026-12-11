"""Contraseñas y tokens de sesión."""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.models.enums import CodigoRol

DURACION_SESION = timedelta(hours=4)
_ALGORITMO = "HS256"
_hasher = PasswordHasher()
# Se usa cuando el correo no existe, para que la respuesta tarde lo mismo.
_HASH_DE_RELLENO = _hasher.hash("contrasena-de-relleno")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verificar_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def verificar_sin_usuario(password: str) -> None:
    verificar_password(_HASH_DE_RELLENO, password)


def generar_password_temporal() -> str:
    return secrets.token_urlsafe(9)


@dataclass(frozen=True)
class Sesion:
    """Datos que se fijan al iniciar sesión y no se vuelven a consultar.

    Un cambio de rol, comunidad o microproyecto se aplica en el siguiente inicio de sesión.
    """

    usuario_id: int
    integrante_id: int | None  # None: cuenta de administración
    rol: CodigoRol
    comunidad_id: int | None
    microproyecto_id: int | None
    debe_cambiar_password: bool
    expira_en: datetime | None = None
    es_administracion: bool = False


def crear_token(sesion: Sesion, secreto: str) -> tuple[str, datetime]:
    ahora = datetime.now(UTC)
    expira = ahora + DURACION_SESION
    claims = {
        "sub": str(sesion.usuario_id),
        "itg": sesion.integrante_id,
        "rol": sesion.rol.value,
        "com": sesion.comunidad_id,
        "mp": sesion.microproyecto_id,
        "dcp": sesion.debe_cambiar_password,
        "adm": sesion.es_administracion,
        "iat": ahora,
        "exp": expira,
    }
    return jwt.encode(claims, secreto, algorithm=_ALGORITMO), expira


def leer_token(token: str, secreto: str) -> Sesion:
    """Lanza jwt.InvalidTokenError si el token es inválido o ya expiró."""
    claims = jwt.decode(
        token,
        secreto,
        algorithms=[_ALGORITMO],
        options={"require": ["sub", "exp", "iat"]},
    )
    try:
        administracion = claims.get("adm") is True
        if administracion and (claims["itg"] is not None or claims["rol"] != CodigoRol.MESA):
            raise ValueError("Cuenta de administración inconsistente")
        return Sesion(
            usuario_id=int(claims["sub"]),
            integrante_id=None if administracion else int(claims["itg"]),
            rol=CodigoRol(claims["rol"]),
            comunidad_id=None if administracion else int(claims["com"]),
            microproyecto_id=claims["mp"],
            debe_cambiar_password=bool(claims["dcp"]),
            expira_en=datetime.fromtimestamp(claims["exp"], UTC),
            es_administracion=administracion,
        )
    except (KeyError, ValueError, TypeError) as error:
        raise jwt.InvalidTokenError("Token incompleto") from error
