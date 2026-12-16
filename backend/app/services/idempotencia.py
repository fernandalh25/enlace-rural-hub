"""Claves de idempotencia: repetir un POST con la misma clave no crea nada nuevo.

La misma clave con el mismo contenido devuelve la respuesta guardada; con otro contenido
o en otra operación, es un conflicto. La clave se guarda en la misma transacción que lo
que se creó, así que una operación que falla no deja la clave usada.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ClaveIdempotencia
from app.services.errores import ConflictoError

VIOLACION_UNICA = "23505"


@dataclass(frozen=True)
class Respuesta:
    estado_http: int
    contenido: dict[str, Any]
    repetida: bool


def huella(solicitud: dict[str, Any]) -> str:
    canonica = json.dumps(solicitud, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonica.encode()).hexdigest()


def _guardada(
    session: Session, usuario_id: int, clave: UUID, operacion: str, hash_solicitud: str
) -> Respuesta | None:
    registro = session.scalar(
        select(ClaveIdempotencia).where(
            ClaveIdempotencia.usuario_id == usuario_id, ClaveIdempotencia.clave == clave
        )
    )
    if registro is None:
        return None
    if registro.operacion != operacion or registro.hash_solicitud != hash_solicitud:
        raise ConflictoError("Esa clave de idempotencia ya se usó con otro contenido")
    return Respuesta(registro.estado_http, registro.respuesta, repetida=True)


def ejecutar_una_vez(
    session: Session,
    *,
    usuario_id: int,
    clave: UUID,
    operacion: str,
    solicitud: dict[str, Any],
    crear: Callable[[], tuple[int, dict[str, Any]]],
    conflicto: str = "Choca con un registro que ya existe; vuelve a cargar",
) -> Respuesta:
    """Ejecuta `crear` (que devuelve estado HTTP y contenido JSON) y hace commit.

    Si dos solicitudes con la misma clave llegan a la vez, la segunda espera a la primera
    y devuelve su respuesta. Otra violación de unicidad es un conflicto (409).
    """
    hash_solicitud = huella(solicitud)
    previa = _guardada(session, usuario_id, clave, operacion, hash_solicitud)
    if previa is not None:
        return previa
    try:
        estado_http, contenido = crear()
        session.add(
            ClaveIdempotencia(
                usuario_id=usuario_id,
                clave=clave,
                operacion=operacion,
                hash_solicitud=hash_solicitud,
                estado_http=estado_http,
                respuesta=contenido,
            )
        )
        session.commit()
    except IntegrityError as error:
        session.rollback()
        previa = _guardada(session, usuario_id, clave, operacion, hash_solicitud)
        if previa is not None:
            return previa
        if getattr(error.orig, "sqlstate", None) == VIOLACION_UNICA:
            raise ConflictoError(conflicto) from None
        raise
    return Respuesta(estado_http, contenido, repetida=False)
