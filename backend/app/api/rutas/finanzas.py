"""API financiera personal y de coordinación (etapas 8 y 9).

- `/finanzas/yo/...`: el estado de cuenta, los comprobantes de pago, las rifas y los
  reembolsos **de quien inició sesión**; nunca de otra persona.
- `/finanzas/fondos/...`: los fondos de los que la persona es responsable vigente (Mesa ve
  todos). Un fondo ajeno responde 404, igual que uno que no existe.
- `/finanzas/archivos`: subir un comprobante (cuerpo binario) y descargarlo, solo si quien
  lo pide puede verlo.

Todas las rutas exigen sesión activa (401 sin ella). Ninguna es pública.
"""

from typing import Annotated, Any
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.api.rutas.presupuesto import ERRORES, ClaveIdempotencia
from app.auth.dependencias import get_session, sesion_activa
from app.auth.seguridad import Sesion
from app.models import Comprobante, Fondo, Periodo
from app.schemas import finanzas as e
from app.services import archivos, cobranza, fondos
from app.services.errores import NoEncontradoError, ReglaDeNegocioError
from app.services.idempotencia import ejecutar_una_vez
from app.services.presupuesto import periodo_por_codigo
from app.services.proyeccion import a_json

router = APIRouter(prefix="/finanzas", tags=["Finanzas personales y de coordinación"])

SesionActiva = Annotated[Sesion, Depends(sesion_activa)]
BD = Annotated[Session, Depends(get_session)]
PeriodoQuery = Annotated[str | None, Query(pattern=r"^[OP]\d{2}$")]


def _yo(sesion: Sesion) -> int:
    if sesion.integrante_id is None:
        raise NoEncontradoError("Tu cuenta no está ligada a una persona")
    return sesion.integrante_id


def _periodo(session: Session, codigo: str | None) -> str:
    if codigo:
        return periodo_por_codigo(session, codigo).codigo
    actual = cobranza.periodo_actual(session)
    if actual is None:
        raise NoEncontradoError("No hay semestre con presupuesto")
    return actual.codigo


def _una_vez(session: Session, sesion: Sesion, clave, operacion: str, datos, crear) -> JSONResponse:
    respuesta = ejecutar_una_vez(
        session, usuario_id=sesion.usuario_id, clave=clave, operacion=operacion,
        solicitud=datos.model_dump(mode="json"),
        crear=lambda: (status.HTTP_201_CREATED, a_json(crear())),
    )  # fmt: skip
    return JSONResponse(respuesta.contenido, status_code=respuesta.estado_http)


# --- Lo propio ----------------------------------------------------------------------


@router.get("/yo", responses=ERRORES)
def resumen_propio(sesion: SesionActiva, session: BD) -> dict:
    """Qué ve la persona en Presupuesto: su estado de cuenta y, si los tiene, sus fondos."""
    actual = cobranza.periodo_actual(session)
    a_cargo = fondos.fondos_a_cargo(session, sesion.integrante_id)
    estado = (
        cobranza.estado_de_cuenta(session, sesion.integrante_id)["resumen"]
        if sesion.integrante_id is not None
        else None
    )
    return a_json(
        {"integrante_id": sesion.integrante_id, "administra_finanzas": fondos.es_finanzas(sesion),
         "periodo_actual": actual.codigo if actual else None, "fondos_a_cargo": len(a_cargo),
         "estado_cuenta": estado}
    )  # fmt: skip


@router.get("/yo/estado-cuenta", responses=ERRORES)
def estado_de_cuenta(sesion: SesionActiva, session: BD) -> dict:
    return a_json(cobranza.estado_de_cuenta(session, _yo(sesion)))


@router.post("/yo/comprobantes-pago", status_code=201, responses=ERRORES)
def reportar_pago(
    datos: e.NuevoComprobantePago, clave: ClaveIdempotencia, sesion: SesionActiva, session: BD
):
    """Sube el comprobante de un pago de cuota. No paga nada: Mesa lo revisa."""
    integrante_id = _yo(sesion)

    def crear() -> dict:
        reporte = cobranza.crear_reporte(
            session, integrante_id=integrante_id, monto=datos.monto, fecha_pago=datos.fecha_pago,
            referencia=datos.referencia, comprobante_id=datos.comprobante_id,
            usuario_id=sesion.usuario_id,
        )  # fmt: skip
        return {"id": reporte.id, "estado": reporte.estado, "monto": reporte.monto_reportado}

    return _una_vez(session, sesion, clave, "REPORTAR_PAGO", datos, crear)


@router.get("/yo/reembolsos", responses=ERRORES)
def mis_reembolsos(sesion: SesionActiva, session: BD) -> list:
    return a_json(fondos.listar_reembolsos(session, solicitante_id=_yo(sesion)))


@router.get("/yo/fondos-reembolso", responses=ERRORES)
def fondos_para_reembolso(sesion: SesionActiva, session: BD, periodo: PeriodoQuery = None) -> list:
    """Fondos a los que la persona puede pedir reembolso: los de su comunidad (general y su
    microproyecto) y los que tiene a cargo."""
    _yo(sesion)
    return fondos.fondos_para_reembolso(session, sesion, _periodo(session, periodo))


@router.post("/yo/reembolsos", status_code=201, responses=ERRORES)
def solicitar_reembolso(
    datos: e.NuevoReembolso, clave: ClaveIdempotencia, sesion: SesionActiva, session: BD
):
    """Factura de un gasto que la persona pagó de su bolsa. Mesa la aprueba y la paga."""
    _yo(sesion)

    def crear() -> dict:
        r = fondos.solicitar_reembolso(
            session, sesion, fondo_periodo_id=datos.fondo_periodo_id, monto=datos.monto,
            concepto=datos.concepto, fecha_gasto=datos.fecha_gasto,
            comprobante_id=datos.comprobante_id,
        )  # fmt: skip
        return {"id": r.id, "estado": r.estado, "monto": r.monto}

    return _una_vez(session, sesion, clave, "SOLICITAR_REEMBOLSO", datos, crear)


# --- Fondos a cargo -----------------------------------------------------------------


def _alcance(session: Session, sesion: Sesion) -> set[int] | None:
    """None: todos (Mesa). Si no, los fondos de los que es responsable vigente."""
    return None if fondos.es_finanzas(sesion) else fondos.fondos_a_cargo(session, sesion.integrante_id)


@router.get("/fondos", responses=ERRORES)
def mis_fondos(sesion: SesionActiva, session: BD, periodo: PeriodoQuery = None) -> list:
    return a_json(
        fondos.listar_fondos(session, _periodo(session, periodo), fondo_ids=_alcance(session, sesion))
    )


@router.get("/fondos/{fondo_periodo_id}", responses=ERRORES)
def ver_fondo(fondo_periodo_id: int, sesion: SesionActiva, session: BD) -> dict:
    fondos.exigir_fondo_visible(session, sesion, fondo_periodo_id)
    return a_json(fondos.detalle_fondo(session, fondo_periodo_id))


@router.post("/fondos/{fondo_periodo_id}/gastos", status_code=201, responses=ERRORES)
def gasto_de_fondo(
    fondo_periodo_id: int, datos: e.GastoDeFondo, clave: ClaveIdempotencia, sesion: SesionActiva,
    session: BD,
):
    """Un responsable registra un gasto pagado con el efectivo del fondo que tiene en
    custodia, con su factura o ticket. Mesa lo revisa y lo marca como comprobado."""
    fondo_periodo = fondos.exigir_fondo_visible(session, sesion, fondo_periodo_id)
    integrante_id = _yo(sesion)
    if fondo_periodo.fondo_id not in fondos.fondos_a_cargo(session, integrante_id):
        raise ReglaDeNegocioError("Solo un responsable del fondo registra gastos desde su custodia")
    tipo = session.get(Fondo, fondo_periodo.fondo_id).tipo
    codigo = session.get(Periodo, fondo_periodo.periodo_id).codigo

    def crear() -> dict:
        gasto = fondos.registrar_gasto(
            session, codigo,
            categoria="PRESUPUESTO_COMUNIDAD" if tipo == "GENERAL" else "PRESUPUESTO_MP",
            monto=datos.monto, fecha=datos.fecha, descripcion=datos.descripcion,
            proveedor=datos.proveedor,
            destinos=[fondos.Destino(monto=datos.monto, fondo_periodo_id=fondo_periodo_id)],
            cuenta="CUSTODIA", custodio_id=integrante_id, comprobante_id=datos.comprobante_id,
            comprobante_de=sesion.usuario_id, usuario_id=sesion.usuario_id,
        )  # fmt: skip
        return {"id": gasto.id, "monto": gasto.monto, "comprobacion": gasto.comprobacion}

    return _una_vez(session, sesion, clave, "GASTO_DE_FONDO", datos, crear)


@router.put("/gastos/{gasto_id}/comprobante", responses=ERRORES)
def comprobante_de_gasto(
    gasto_id: int, datos: e.ComprobanteDeGasto, sesion: SesionActiva, session: BD
) -> dict:
    """Adjunta la factura o el ticket de un gasto del fondo (Mesa o un responsable)."""
    gasto = fondos.adjuntar_comprobante(
        session, sesion, gasto_id, version=datos.version, comprobante_id=datos.comprobante_id
    )
    session.commit()
    return {"id": gasto.id, "comprobante_id": gasto.comprobante_id, "version": gasto.version}


# --- Archivos privados --------------------------------------------------------------


async def _cuerpo_limitado(request: Request) -> bytes:
    declarado = request.headers.get("content-length")
    if declarado and declarado.isdigit() and int(declarado) > archivos.TAMANO_MAXIMO:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "El archivo pasa de 10 MB")
    partes, total = [], 0
    async for parte in request.stream():
        total += len(parte)
        if total > archivos.TAMANO_MAXIMO:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "El archivo pasa de 10 MB")
        partes.append(parte)
    return b"".join(partes)


@router.post(
    "/archivos",
    status_code=201,
    responses=ERRORES,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {t: {"schema": {"type": "string", "format": "binary"}}
                        for t in archivos.EXTENSIONES},
        }
    },
)  # fmt: skip
async def subir_archivo(
    request: Request,
    sesion: SesionActiva,
    session: BD,
    nombre: Annotated[str | None, Header(alias="X-Nombre-Archivo", max_length=600)] = None,
) -> dict[str, Any]:
    """Sube un comprobante (PDF, JPEG, PNG o WebP de hasta 10 MB) como cuerpo binario, con
    su tipo en `Content-Type` y, opcional, su nombre en `X-Nombre-Archivo` (codificado como
    URL). Devuelve el id para ligarlo a un pago, reembolso o gasto."""
    datos = await _cuerpo_limitado(request)

    def guardar() -> dict[str, Any]:
        comprobante = archivos.guardar(
            session, datos, tipo_declarado=request.headers.get("content-type"),
            nombre_original=unquote(nombre) if nombre else None,
            integrante_id=sesion.integrante_id, usuario_id=sesion.usuario_id,
        )  # fmt: skip
        session.commit()
        return a_json(archivos.descripcion(comprobante))

    return await run_in_threadpool(guardar)


@router.get(
    "/archivos/{comprobante_id}",
    responses={**ERRORES, 200: {"content": {t: {} for t in archivos.EXTENSIONES}}},
    response_class=Response,
)
def descargar_archivo(comprobante_id: int, sesion: SesionActiva, session: BD) -> Response:
    """Solo para Mesa, quien lo subió, la persona a la que pertenece o un responsable del
    fondo al que respalda. Para cualquier otra persona, el archivo no existe (404)."""
    comprobante = session.get(Comprobante, comprobante_id)
    if comprobante is None or not fondos.puede_ver_comprobante(session, sesion, comprobante):
        raise NoEncontradoError("No existe el comprobante")
    contenido = archivos.leer(comprobante)
    extension = archivos.EXTENSIONES[comprobante.tipo_mime]
    return Response(
        contenido,
        media_type=comprobante.tipo_mime,
        headers={
            "Content-Disposition": f'attachment; filename="comprobante-{comprobante.id}.{extension}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
