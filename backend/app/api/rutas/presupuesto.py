"""API de Presupuesto, etapa 7: planeación, brigadas, transporte y proyección.

Todo el router exige la dependencia `finanzas` (hoy, solo Mesa): sin sesión responde 401
y con otro rol, 403. Ningún endpoint de aquí es público. Ver docs/presupuesto/api.md.
"""

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth.dependencias import finanzas, get_session
from app.auth.seguridad import Sesion
from app.models import Actividad, RevisionPresupuesto, SupuestoProyeccion
from app.schemas import presupuesto as esquemas
from app.schemas.comun import Mensaje
from app.services import brigadas, presupuesto
from app.services.idempotencia import ejecutar_una_vez
from app.services.proyeccion import lineas_transporte, proyeccion_cuotas, proyectar

router = APIRouter(
    prefix="/presupuesto", tags=["Presupuesto"], dependencies=[Depends(finanzas)]
)

PeriodoRuta = Annotated[str, Path(pattern=r"^[OP]\d{2}$", examples=["O26"])]
TipoRuta = Annotated[str, Path(pattern=r"^(SIMPLE|DOBLE)$")]
CodigoSupuesto = Annotated[str, Path(pattern=r"^[A-Z0-9_]+$")]
ClaveIdempotencia = Annotated[
    UUID,
    Header(
        alias="Idempotency-Key",
        description="UUID que genera el cliente; repetirlo no duplica el registro",
    ),
]
ERRORES: dict[int | str, dict[str, Any]] = {
    404: {"model": Mensaje},
    409: {"model": Mensaje, "description": "Versión vieja o transición repetida"},
    422: {"model": Mensaje},
}


def _revision(revision: RevisionPresupuesto | None) -> dict[str, Any] | None:
    if revision is None:
        return None
    return {
        "numero": revision.numero,
        "tipo": revision.tipo,
        "motivo": revision.motivo,
        "creado_en": revision.creado_en,
        "creado_por": revision.creado_por,
        "linea_base": revision.linea_base,
        "cambios": revision.cambios,
    }


def _semestre(
    session: Session, codigo: str, resultado: presupuesto.Resultado | None = None
) -> dict[str, Any]:
    return {
        "semestre": presupuesto.detalle_semestre(session, codigo),
        "revision": _revision(resultado.revision if resultado else None),
        "advertencias": resultado.advertencias if resultado else [],
    }


def _brigada(session: Session, actividad: Actividad, advertencias: list[str]) -> dict[str, Any]:
    detalle = brigadas.detalle_brigada(session, actividad)
    detalle["advertencias"] = advertencias + detalle["advertencias"]
    return detalle


def _json(modelo: type, contenido: dict[str, Any]) -> dict[str, Any]:
    return modelo.model_validate(contenido).model_dump(mode="json")


def _periodo_id(session: Session, codigo: str) -> int:
    return presupuesto.periodo_por_codigo(session, codigo).id


# --- Semestre -----------------------------------------------------------------------


@router.get("/semestres", response_model=list[esquemas.SemestreResumen])
def listar_semestres(session: Session = Depends(get_session)) -> list[dict]:
    return presupuesto.listar_semestres(session)


@router.get(
    "/semestres/{periodo}", response_model=esquemas.SemestreDetalle, responses=ERRORES
)
def ver_semestre(periodo: PeriodoRuta, session: Session = Depends(get_session)) -> dict:
    return presupuesto.detalle_semestre(session, periodo)


@router.patch(
    "/semestres/{periodo}", response_model=esquemas.ResultadoSemestre, responses=ERRORES
)
def cambiar_semestre(
    datos: esquemas.CambioSemestre,
    periodo: PeriodoRuta,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    """Cupo mínimo, capacidad habitual y FASE (configurables por semestre)."""
    cambios = datos.model_dump(exclude={"version"}, exclude_none=True)
    presupuesto.actualizar_semestre(
        session, periodo, version=datos.version, cambios=cambios, usuario_id=sesion.usuario_id
    )
    session.commit()
    return _semestre(session, periodo)


@router.put(
    "/semestres/{periodo}/cuota", response_model=esquemas.ResultadoCuota, responses=ERRORES
)
def configurar_cuota(
    datos: esquemas.NuevaCuota,
    periodo: PeriodoRuta,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    """Reemplaza la cuota y sus parcialidades completas. Las parcialidades cambiadas se
    versionan; las obligaciones existentes no cambian. Aprobado: revisión con motivo."""
    periodo_id = _periodo_id(session, periodo)
    antes = proyeccion_cuotas(session, periodo_id)
    resultado = presupuesto.configurar_cuota(
        session,
        periodo,
        datos.cuota_total,
        [(p.fecha_limite, p.monto) for p in datos.parcialidades],
        version=datos.version,
        motivo=datos.motivo,
        usuario_id=sesion.usuario_id,
    )
    despues = proyeccion_cuotas(session, periodo_id)
    session.commit()
    return {
        **_semestre(session, periodo, resultado),
        "parcialidades_cambiadas": resultado.datos["cambiadas"],
        "obligaciones_existentes": resultado.datos["obligaciones_existentes"],
        "antes": antes,
        "despues": despues,
    }


@router.post(
    "/semestres/{periodo}/aprobacion",
    response_model=esquemas.ResultadoSemestre,
    responses=ERRORES,
)
def aprobar(
    datos: esquemas.ConVersion,
    periodo: PeriodoRuta,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    """BORRADOR → APROBADO. Guarda la línea base (revisión 1, tipo APROBACION)."""
    resultado = presupuesto.aprobar(
        session, periodo, version=datos.version, usuario_id=sesion.usuario_id
    )
    session.commit()
    return _semestre(session, periodo, resultado)


@router.get(
    "/semestres/{periodo}/revisiones", response_model=list[esquemas.Revision], responses=ERRORES
)
def listar_revisiones(periodo: PeriodoRuta, session: Session = Depends(get_session)) -> list:
    return [
        _revision(r)
        for r in presupuesto.listar_revisiones(session, _periodo_id(session, periodo))
    ]


@router.post(
    "/semestres/{periodo}/revisiones",
    response_model=esquemas.ResultadoSemestre,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORES,
)
def revisar(
    datos: esquemas.ConMotivo,
    periodo: PeriodoRuta,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    """Revisión extraordinaria: fija como línea base la proyección actual, con motivo."""
    resultado = presupuesto.revisar(
        session, periodo, version=datos.version, motivo=datos.motivo,
        usuario_id=sesion.usuario_id,
    )
    session.commit()
    return _semestre(session, periodo, resultado)


@router.post(
    "/semestres/{periodo}/cierre-financiero",
    response_model=esquemas.ResultadoSemestre,
    responses=ERRORES,
)
def cerrar(
    datos: esquemas.ConMotivo,
    periodo: PeriodoRuta,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    """Cierre financiero. Los adeudos no lo impiden; no cambia el periodo de Voluntariado."""
    resultado = presupuesto.cerrar_financiero(
        session, periodo, version=datos.version, motivo=datos.motivo,
        usuario_id=sesion.usuario_id,
    )
    session.commit()
    return _semestre(session, periodo, resultado)


# --- Tarifas y plan -----------------------------------------------------------------


@router.get(
    "/semestres/{periodo}/tarifas", response_model=list[esquemas.Tarifa], responses=ERRORES
)
def listar_tarifas(
    periodo: PeriodoRuta,
    historial: bool = Query(False, description="Incluir las versiones reemplazadas"),
    session: Session = Depends(get_session),
) -> list[dict]:
    return presupuesto.listar_tarifas(session, _periodo_id(session, periodo), historial=historial)


@router.put(
    "/semestres/{periodo}/tarifas/{comunidad_id}/{tipo}/{plazas}",
    response_model=esquemas.ResultadoTarifa,
    responses=ERRORES,
)
def fijar_tarifa(
    datos: esquemas.NuevaTarifa,
    comunidad_id: int,
    plazas: int,
    periodo: PeriodoRuta,
    tipo: TipoRuta,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    """Crea o reemplaza una tarifa. Solo cambia las salidas programadas sin precio
    confirmado; las confirmadas y las realizadas conservan su costo."""
    resultado = presupuesto.fijar_tarifa(
        session, periodo, comunidad_id, tipo, plazas,
        version=datos.version, monto=datos.monto, incluye_iva=datos.incluye_iva,
        motivo=datos.motivo, usuario_id=sesion.usuario_id,
    )
    tarifa_id = resultado.datos["tarifa"].id
    session.commit()
    tarifa = next(
        t for t in presupuesto.listar_tarifas(session, _periodo_id(session, periodo), historial=True)
        if t["id"] == tarifa_id
    )
    return {
        "tarifa": tarifa,
        "salidas_actualizadas": resultado.datos["salidas_actualizadas"],
        "salidas_con_precio_confirmado": resultado.datos["salidas_con_precio_confirmado"],
        "revision": _revision(resultado.revision),
        "advertencias": resultado.advertencias,
    }


@router.get("/semestres/{periodo}/plan", response_model=list[esquemas.LineaPlan], responses=ERRORES)
def ver_plan(periodo: PeriodoRuta, session: Session = Depends(get_session)) -> list[dict]:
    return [x.como_dict() for x in lineas_transporte(session, _periodo_id(session, periodo))]


@router.put(
    "/semestres/{periodo}/plan/{comunidad_id}/{tipo}/{plazas}",
    response_model=esquemas.ResultadoPlan,
    responses=ERRORES,
)
def fijar_plan(
    datos: esquemas.NuevaLineaPlan,
    comunidad_id: int,
    plazas: int,
    periodo: PeriodoRuta,
    tipo: TipoRuta,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    resultado = presupuesto.fijar_plan(
        session, periodo, comunidad_id, tipo, plazas,
        version=datos.version, cantidad=datos.cantidad, motivo=datos.motivo,
        usuario_id=sesion.usuario_id,
    )
    session.commit()
    linea = next(
        x for x in lineas_transporte(session, _periodo_id(session, periodo))
        if (x.comunidad_id, x.tipo_brigada, x.plazas) == (comunidad_id, tipo, plazas)
    )
    return {
        "linea": linea.como_dict(),
        "revision": _revision(resultado.revision),
        "advertencias": resultado.advertencias,
    }


# --- Brigadas y salidas -------------------------------------------------------------


@router.get(
    "/semestres/{periodo}/brigadas", response_model=list[esquemas.Brigada], responses=ERRORES
)
def listar_brigadas(periodo: PeriodoRuta, session: Session = Depends(get_session)) -> list:
    return brigadas.listar_brigadas(session, _periodo_id(session, periodo))


@router.post(
    "/brigadas",
    response_model=esquemas.Brigada,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORES,
)
def programar_brigada(
    datos: esquemas.NuevaBrigada,
    clave: ClaveIdempotencia,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> JSONResponse:
    """Programa una brigada con una salida por comunidad. Con la misma clave, devuelve la
    brigada ya creada."""

    def crear() -> tuple[int, dict[str, Any]]:
        resultado = brigadas.crear_brigada(
            session,
            periodo=datos.periodo,
            nombre=datos.nombre,
            salidas=[brigadas.DatosSalida(**s.model_dump()) for s in datos.salidas],
            usuario_id=sesion.usuario_id,
        )
        contenido = _brigada(session, resultado.datos["actividad"], resultado.advertencias)
        return status.HTTP_201_CREATED, _json(esquemas.Brigada, contenido)

    respuesta = ejecutar_una_vez(
        session, usuario_id=sesion.usuario_id, clave=clave, operacion="PROGRAMAR_BRIGADA",
        solicitud=datos.model_dump(mode="json"), crear=crear,
    )
    return JSONResponse(respuesta.contenido, status_code=respuesta.estado_http)


@router.get("/brigadas/{brigada_id}", response_model=esquemas.Brigada, responses=ERRORES)
def ver_brigada(brigada_id: int, session: Session = Depends(get_session)) -> dict:
    return brigadas.detalle_brigada(session, brigadas.obtener_brigada(session, brigada_id))


@router.patch("/brigadas/{brigada_id}", response_model=esquemas.Brigada, responses=ERRORES)
def editar_brigada(
    brigada_id: int,
    datos: esquemas.CambioBrigada,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    actividad = brigadas.editar_brigada(
        session, brigada_id, version=datos.version, nombre=datos.nombre,
        usuario_id=sesion.usuario_id,
    )
    session.commit()
    return _brigada(session, actividad, [])


@router.post(
    "/brigadas/{brigada_id}/salidas",
    response_model=esquemas.Brigada,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORES,
)
def agregar_salida(
    brigada_id: int,
    datos: esquemas.SalidaAgregada,
    clave: ClaveIdempotencia,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> JSONResponse:
    def crear() -> tuple[int, dict[str, Any]]:
        resultado = brigadas.agregar_salida(
            session, brigada_id, version=datos.version,
            datos=brigadas.DatosSalida(**datos.salida.model_dump()),
            usuario_id=sesion.usuario_id,
        )
        contenido = _brigada(session, resultado.datos["actividad"], resultado.advertencias)
        return status.HTTP_201_CREATED, _json(esquemas.Brigada, contenido)

    respuesta = ejecutar_una_vez(
        session, usuario_id=sesion.usuario_id, clave=clave, operacion="AGREGAR_SALIDA",
        solicitud={"brigada_id": brigada_id, **datos.model_dump(mode="json")}, crear=crear,
        conflicto="Esa comunidad ya tiene salida en la brigada",
    )
    return JSONResponse(respuesta.contenido, status_code=respuesta.estado_http)


def _respuesta_salida(session: Session, resultado: presupuesto.Resultado) -> dict:
    session.commit()
    return _brigada(session, resultado.datos["actividad"], resultado.advertencias)


@router.patch("/salidas/{salida_id}", response_model=esquemas.Brigada, responses=ERRORES)
def editar_salida(
    salida_id: int,
    datos: esquemas.CambioSalida,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    """Fechas, tipo, plazas y participantes confirmados de una salida programada."""
    resultado = brigadas.editar_salida(
        session, salida_id, version=datos.version,
        cambios=datos.model_dump(exclude={"version"}, exclude_unset=True),
        usuario_id=sesion.usuario_id,
    )
    return _respuesta_salida(session, resultado)


@router.post("/salidas/{salida_id}/precio", response_model=esquemas.Brigada, responses=ERRORES)
def confirmar_precio(
    salida_id: int,
    datos: esquemas.PrecioSalida,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    """Confirma el precio acordado con el proveedor. Una tarifa nueva ya no lo cambia."""
    resultado = brigadas.confirmar_precio(
        session, salida_id, version=datos.version, costo=datos.costo, motivo=datos.motivo,
        usuario_id=sesion.usuario_id,
    )
    return _respuesta_salida(session, resultado)


@router.post(
    "/salidas/{salida_id}/cancelacion", response_model=esquemas.Brigada, responses=ERRORES
)
def cancelar_salida(
    salida_id: int,
    datos: esquemas.ConMotivo,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    resultado = brigadas.cancelar_salida(
        session, salida_id, version=datos.version, motivo=datos.motivo,
        usuario_id=sesion.usuario_id,
    )
    return _respuesta_salida(session, resultado)


@router.post(
    "/salidas/{salida_id}/realizacion", response_model=esquemas.Brigada, responses=ERRORES
)
def realizar_salida(
    salida_id: int,
    datos: esquemas.Realizacion,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    """Marca la salida como realizada. Bajo el cupo mínimo exige `excepcion_motivo`. No
    crea puntos: se registran en Voluntariado con `actividad_id`."""
    resultado = brigadas.realizar_salida(
        session, salida_id, version=datos.version, participantes=datos.participantes,
        costo_real=datos.costo_real, excepcion_motivo=datos.excepcion_motivo,
        usuario_id=sesion.usuario_id,
    )
    return _respuesta_salida(session, resultado)


# --- Transporte ---------------------------------------------------------------------


@router.get(
    "/semestres/{periodo}/transporte/por-pagar",
    response_model=list[esquemas.SemanaPorPagar],
    responses=ERRORES,
)
def por_pagar(
    periodo: PeriodoRuta,
    hasta: date | None = None,
    session: Session = Depends(get_session),
) -> list[dict]:
    return brigadas.por_pagar(session, _periodo_id(session, periodo), hasta=hasta)


@router.post(
    "/transporte/pagos",
    response_model=esquemas.PagoTransporte,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORES,
)
def pagar_transporte(
    datos: esquemas.NuevoPagoTransporte,
    clave: ClaveIdempotencia,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> JSONResponse:
    """Pago semanal al proveedor: un gasto TRANSPORTE, una asignación por salida y su
    egreso de la caja central. El comprobante se adjunta después (etapa 9)."""

    def crear() -> tuple[int, dict[str, Any]]:
        resultado = brigadas.pagar_transporte(
            session, fecha=datos.fecha, salida_ids=datos.salida_ids, proveedor=datos.proveedor,
            referencia=datos.referencia, nota=datos.nota, usuario_id=sesion.usuario_id,
        )
        gasto = resultado.datos["gasto"]
        contenido = {
            "gasto_id": gasto.id,
            "movimiento_caja_id": resultado.datos["movimiento"].id,
            "fecha": gasto.fecha,
            "monto": gasto.monto,
            "proveedor": gasto.proveedor,
            "salida_ids": sorted(datos.salida_ids),
            "comprobacion": "PENDIENTE",
            "advertencias": resultado.advertencias,
        }
        return status.HTTP_201_CREATED, _json(esquemas.PagoTransporte, contenido)

    respuesta = ejecutar_una_vez(
        session, usuario_id=sesion.usuario_id, clave=clave, operacion="PAGAR_TRANSPORTE",
        solicitud=datos.model_dump(mode="json"), crear=crear,
        conflicto="Alguna de las salidas ya tiene un pago de transporte",
    )
    return JSONResponse(respuesta.contenido, status_code=respuesta.estado_http)


# --- Proyección y supuestos ---------------------------------------------------------


@router.get(
    "/semestres/{periodo}/proyeccion", response_model=esquemas.Proyeccion, responses=ERRORES
)
def ver_proyeccion(periodo: PeriodoRuta, session: Session = Depends(get_session)) -> dict:
    """Recalculada en cada consulta. Separa proyectado, recibido, caja real, comprometido y
    disponible, y compara contra la línea base vigente."""
    return proyectar(session, _periodo_id(session, periodo))


def _supuesto(fila: SupuestoProyeccion) -> dict[str, Any]:
    return {
        "codigo": fila.codigo, "nombre": fila.nombre, "descripcion": fila.descripcion,
        "monto": fila.monto, "activo": fila.activo, "simulado": fila.simulado,
        "version": fila.version,
    }


@router.get(
    "/semestres/{periodo}/supuestos",
    response_model=list[esquemas.SupuestoDemo],
    responses=ERRORES,
)
def listar_supuestos(periodo: PeriodoRuta, session: Session = Depends(get_session)) -> list:
    """Supuestos simulados de la demo. Fuera de la demo, la lista siempre está vacía."""
    return [
        _supuesto(s)
        for s in presupuesto.listar_supuestos(session, _periodo_id(session, periodo))
    ]


@router.patch(
    "/semestres/{periodo}/supuestos/{codigo}",
    response_model=esquemas.SupuestoDemo,
    responses=ERRORES,
)
def cambiar_supuesto(
    datos: esquemas.CambioSupuesto,
    codigo: CodigoSupuesto,
    periodo: PeriodoRuta,
    sesion: Sesion = Depends(finanzas),
    session: Session = Depends(get_session),
) -> dict:
    """Solo en la demo: cambia el monto o desactiva el supuesto. No crea dinero."""
    fila = presupuesto.actualizar_supuesto(
        session, periodo, codigo, version=datos.version, monto=datos.monto,
        activo=datos.activo, usuario_id=sesion.usuario_id,
    )
    session.commit()
    return _supuesto(fila)
