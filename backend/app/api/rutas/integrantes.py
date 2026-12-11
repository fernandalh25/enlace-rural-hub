from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencias import (
    edicion_voluntariado,
    get_session,
    lectura_voluntariado,
    solo_administracion,
)
from app.auth.seguridad import Sesion
from app.models import Integrante, Microproyecto, Periodo
from app.models.enums import CodigoRol, EstadoPeriodo
from app.schemas.comun import Mensaje
from app.schemas.integrantes import (
    CambioMicroproyecto,
    CambioRol,
    Cuenta,
    EdicionCuenta,
    EdicionIntegrante,
    Expediente,
    Listado,
    NuevaCuenta,
    NuevoIntegrante,
)
from app.schemas.movimientos import Historial
from app.services import consultas
from app.services.auditoria import registrar_auditoria
from app.services.cuentas import actualizar_cuenta, crear_cuenta
from app.services.errores import NoEncontradoError, ReglaDeNegocioError
from app.services.integrantes import (
    cambiar_microproyecto,
    cambiar_rol,
    crear_integrante,
    normalizar_nombre,
)

router = APIRouter(prefix="/integrantes", tags=["Integrantes"])
CODIGO_PERIODO = r"^[OP]\d{2}$"
ERRORES = {404: {"model": Mensaje}, 422: {"model": Mensaje}}


def _expediente(session: Session, sesion: Sesion, integrante_id: int) -> dict:
    return consultas.expediente(
        session, sesion, integrante_id, consultas.resolver_periodo(session, None)
    )


@router.get("", response_model=Listado)
def listar(
    busqueda: str | None = Query(default=None, max_length=100),
    comunidad_id: int | None = None,
    microproyecto_id: int | None = None,
    rol: CodigoRol | None = None,
    activo: bool | None = True,
    periodo: str | None = Query(default=None, pattern=CODIGO_PERIODO),
    pagina: int = Query(default=1, ge=1),
    por_pagina: int = Query(default=50, ge=1, le=200),
    sesion: Sesion = Depends(lectura_voluntariado),
    session: Session = Depends(get_session),
) -> dict:
    """Personas que puede ver tu rol. El resumen usa los mismos filtros."""
    return consultas.listar(
        session,
        sesion,
        periodo=consultas.resolver_periodo(session, periodo),
        busqueda=busqueda,
        comunidad_id=comunidad_id,
        microproyecto_id=microproyecto_id,
        rol=rol,
        activo=activo,
        pagina=pagina,
        por_pagina=por_pagina,
    )


@router.post(
    "", response_model=Expediente, status_code=status.HTTP_201_CREATED, responses=ERRORES
)
def registrar(
    datos: NuevoIntegrante,
    sesion: Sesion = Depends(edicion_voluntariado),
    session: Session = Depends(get_session),
) -> dict:
    """Nuevo ingreso: rol Voluntariado y 16 puntos pendientes en el periodo abierto."""
    periodo_id = session.scalar(select(Periodo.id).where(Periodo.estado == EstadoPeriodo.ABIERTO))
    if periodo_id is None:
        raise ReglaDeNegocioError("No hay un periodo abierto")
    integrante = crear_integrante(
        session,
        nombre=datos.nombre,
        comunidad_id=datos.comunidad_id,
        microproyecto_id=datos.microproyecto_id,
        periodo_id=periodo_id,
        fecha_ingreso=datos.fecha_ingreso,
        usuario_id=sesion.usuario_id,
    )
    session.commit()
    return _expediente(session, sesion, integrante.id)


@router.get("/{integrante_id}", response_model=Expediente, responses=ERRORES)
def ver(
    integrante_id: int,
    periodo: str | None = Query(default=None, pattern=CODIGO_PERIODO),
    sesion: Sesion = Depends(lectura_voluntariado),
    session: Session = Depends(get_session),
) -> dict:
    """Expediente y "Mi progreso". Responde 404 si tu rol no puede ver a esa persona."""
    return consultas.expediente(
        session, sesion, integrante_id, consultas.resolver_periodo(session, periodo)
    )


@router.patch("/{integrante_id}", response_model=Expediente, responses=ERRORES)
def editar(
    integrante_id: int,
    datos: EdicionIntegrante,
    sesion: Sesion = Depends(edicion_voluntariado),
    session: Session = Depends(get_session),
) -> dict:
    """Nombre y activo. La comunidad no se puede cambiar."""
    integrante = session.scalar(
        select(Integrante).where(Integrante.id == integrante_id).with_for_update()
    )
    if integrante is None:
        raise NoEncontradoError("La persona no existe")
    antes = {"nombre": integrante.nombre, "activo": integrante.activo}
    if datos.nombre is not None:
        integrante.nombre = " ".join(datos.nombre.split())
        integrante.nombre_normalizado = normalizar_nombre(integrante.nombre)
    if datos.activo is not None:
        integrante.activo = datos.activo
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=sesion.usuario_id,
        accion="EDITAR",
        entidad="integrantes",
        entidad_id=integrante_id,
        antes=antes,
        despues={"nombre": integrante.nombre, "activo": integrante.activo},
    )
    session.commit()
    return _expediente(session, sesion, integrante_id)


@router.put("/{integrante_id}/rol", response_model=Expediente, responses=ERRORES)
def asignar_rol(
    integrante_id: int,
    datos: CambioRol,
    sesion: Sesion = Depends(solo_administracion),
    session: Session = Depends(get_session),
) -> dict:
    """Surte efecto la próxima vez que la persona inicie sesión."""
    _existe(session, integrante_id)
    cambiar_rol(session, integrante_id, datos.rol, usuario_id=sesion.usuario_id)
    session.commit()
    return _expediente(session, sesion, integrante_id)


@router.put("/{integrante_id}/microproyecto", response_model=Expediente, responses=ERRORES)
def asignar_microproyecto(
    integrante_id: int,
    datos: CambioMicroproyecto,
    sesion: Sesion = Depends(solo_administracion),
    session: Session = Depends(get_session),
) -> dict:
    _existe(session, integrante_id)
    codigo = session.scalar(
        select(Microproyecto.codigo).where(Microproyecto.id == datos.microproyecto_id)
    )
    if codigo is None:
        raise ReglaDeNegocioError("El microproyecto no existe")
    cambiar_microproyecto(
        session, integrante_id, codigo, desde=datos.desde, usuario_id=sesion.usuario_id
    )
    session.commit()
    return _expediente(session, sesion, integrante_id)


@router.post(
    "/{integrante_id}/cuenta",
    response_model=Cuenta,
    status_code=status.HTTP_201_CREATED,
    responses={**ERRORES, 409: {"model": Mensaje}},
)
def nueva_cuenta(
    integrante_id: int,
    datos: NuevaCuenta,
    sesion: Sesion = Depends(solo_administracion),
    session: Session = Depends(get_session),
) -> Cuenta:
    """Crea la cuenta. La contraseña temporal se muestra solo en esta respuesta."""
    usuario, temporal = crear_cuenta(
        session, integrante_id, datos.email, usuario_id=sesion.usuario_id
    )
    session.commit()
    return Cuenta(
        email=usuario.email,
        activo=usuario.activo,
        debe_cambiar_password=True,
        password_temporal=temporal,
    )


@router.patch("/{integrante_id}/cuenta", response_model=Cuenta, responses=ERRORES)
def editar_cuenta(
    integrante_id: int,
    datos: EdicionCuenta,
    sesion: Sesion = Depends(solo_administracion),
    session: Session = Depends(get_session),
) -> Cuenta:
    """Activa o desactiva la cuenta, o genera una nueva contraseña temporal."""
    usuario, temporal = actualizar_cuenta(
        session,
        integrante_id,
        activo=datos.activo,
        restablecer=datos.restablecer_password,
        usuario_id=sesion.usuario_id,
    )
    session.commit()
    return Cuenta(
        email=usuario.email,
        activo=usuario.activo,
        debe_cambiar_password=usuario.debe_cambiar_password,
        password_temporal=temporal,
    )


@router.get("/{integrante_id}/movimientos", response_model=Historial, responses=ERRORES)
def movimientos(
    integrante_id: int,
    periodo: str | None = Query(
        default=None, pattern=CODIGO_PERIODO, description="Vacío: todos los periodos"
    ),
    pagina: int = Query(default=1, ge=1),
    por_pagina: int = Query(default=50, ge=1, le=200),
    sesion: Sesion = Depends(lectura_voluntariado),
    session: Session = Depends(get_session),
) -> dict:
    return consultas.historial(
        session,
        sesion,
        integrante_id,
        periodo=consultas.resolver_periodo(session, periodo) if periodo else None,
        pagina=pagina,
        por_pagina=por_pagina,
    )


def _existe(session: Session, integrante_id: int) -> None:
    if session.get(Integrante, integrante_id) is None:
        raise NoEncontradoError("La persona no existe")
