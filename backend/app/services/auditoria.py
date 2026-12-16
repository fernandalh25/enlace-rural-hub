from typing import Any

from sqlalchemy.orm import Session

from app.models import Auditoria


def registrar_auditoria(
    session: Session,
    *,
    usuario_id: int | None,
    accion: str,
    entidad: str,
    entidad_id: int,
    antes: dict[str, Any] | None = None,
    despues: dict[str, Any] | None = None,
) -> None:
    """Se guarda en la misma transacción que el cambio. Nunca incluyas contraseñas."""
    session.add(
        Auditoria(
            usuario_id=usuario_id,
            accion=accion,
            entidad=entidad,
            entidad_id=entidad_id,
            antes=antes,
            despues=despues,
        )
    )
    session.flush()
