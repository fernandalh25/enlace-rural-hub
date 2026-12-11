from fastapi import APIRouter, Depends
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.auth.dependencias import get_session, sesion_activa
from app.models import Comunidad, Microproyecto, Periodo, ReglaPuntuacion, Rol, TipoMovimiento
from app.models.enums import EstadoPeriodo
from app.schemas.integrantes import Catalogos

router = APIRouter(tags=["Catálogos"], dependencies=[Depends(sesion_activa)])


@router.get("/catalogos", response_model=Catalogos)
def catalogos(session: Session = Depends(get_session)) -> dict:
    """Opciones para filtros y formularios, con los pesos del periodo abierto."""
    periodo = session.scalar(select(Periodo).where(Periodo.estado == EstadoPeriodo.ABIERTO))
    tipos = session.execute(
        select(
            TipoMovimiento.codigo,
            TipoMovimiento.nombre,
            TipoMovimiento.unidad,
            ReglaPuntuacion.puntos_por_unidad,
            ReglaPuntuacion.cantidad_maxima.label("cantidad_maxima_anual"),
            func.coalesce(ReglaPuntuacion.cuenta_para_meta, False).label("cuenta_para_meta"),
        )
        .outerjoin(
            ReglaPuntuacion,
            and_(
                ReglaPuntuacion.tipo_id == TipoMovimiento.id,
                ReglaPuntuacion.periodo_id == (periodo.id if periodo else None),
            ),
        )
        .order_by(TipoMovimiento.id)
    ).mappings()
    return {
        "periodo_abierto": periodo.codigo if periodo else None,
        "fecha_corte": periodo.fecha_corte if periodo else None,
        "meta_semestre": periodo.meta_semestre if periodo else None,
        "comunidades": session.execute(
            select(Comunidad.id, Comunidad.nombre).order_by(Comunidad.nombre)
        ).mappings().all(),
        "microproyectos": session.execute(
            select(Microproyecto.id, Microproyecto.codigo).order_by(Microproyecto.codigo)
        ).mappings().all(),
        "roles": session.execute(select(Rol.codigo, Rol.nombre).order_by(Rol.id)).mappings().all(),
        "tipos_movimiento": tipos.all(),
    }
