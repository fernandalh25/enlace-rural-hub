from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencias import edicion_voluntariado, get_session
from app.auth.seguridad import Sesion
from app.models.enums import ClaseMovimiento
from app.schemas.comun import Mensaje
from app.schemas.movimientos import LoteRechazado, LoteRegistrado, Movimiento, NuevoLote, Reverso
from app.services import consultas
from app.services.errores import ConflictoError
from app.services.lotes import ElementoLote, registrar_lote
from app.services.puntuacion import revertir

router = APIRouter(prefix="/movimientos", tags=["Movimientos"])


@router.post(
    "",
    response_model=LoteRegistrado,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": LoteRegistrado, "description": "El lote ya se había registrado"},
        409: {"model": Mensaje},
        422: {"model": LoteRechazado},
    },
)
def registrar(
    datos: NuevoLote,
    response: Response,
    sesion: Sesion = Depends(edicion_voluntariado),
    session: Session = Depends(get_session),
) -> dict:
    """Registra una o varias personas a la vez. Se guardan todas o ninguna."""
    argumentos = {
        "lote_id": datos.lote_id,
        "descripcion": datos.descripcion,
        "clase": ClaseMovimiento(datos.clase),
        "fecha": datos.fecha_actividad,
        "motivo": datos.motivo,
        "elementos": [ElementoLote(e.integrante_id, e.tipo, e.cantidad) for e in datos.elementos],
        "usuario_id": sesion.usuario_id,
        "actividad_id": datos.actividad_id,
    }
    try:
        lote, repetido = registrar_lote(session, **argumentos)
        session.commit()
    except IntegrityError:
        # Dos envíos simultáneos del mismo lote: se devuelve el que ya se guardó.
        session.rollback()
        lote, repetido = registrar_lote(session, **argumentos)
        if not repetido:
            raise ConflictoError("No se pudo registrar el lote; inténtalo de nuevo") from None
    if repetido:
        response.status_code = status.HTTP_200_OK
    return {
        "lote_id": lote.id,
        "repetido": repetido,
        "movimientos": consultas.movimientos_por(session, sesion, lote_id=lote.id),
    }


@router.post(
    "/{movimiento_id}/reverso",
    response_model=Movimiento,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": Mensaje}, 422: {"model": Mensaje}},
)
def revertir_movimiento(
    movimiento_id: int,
    datos: Reverso,
    sesion: Sesion = Depends(edicion_voluntariado),
    session: Session = Depends(get_session),
) -> dict:
    reverso = revertir(session, movimiento_id, motivo=datos.motivo, usuario_id=sesion.usuario_id)
    session.commit()
    return consultas.movimientos_por(session, sesion, movimiento_id=reverso.id)[0]
