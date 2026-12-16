"""API de Presupuesto para Mesa, etapas 8 y 9: tablero, simulación, cuotas, pagos, ajustes,
comprobantes, rifas, donativos, eventos, fondos, responsables, entregas, gastos,
reembolsos y libro de caja.

Todo el router exige la dependencia `finanzas` (Mesa): sin sesión responde 401 y con otro
rol, 403. El dinero va como texto decimal. Ver docs/presupuesto/api.md.
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.rutas.presupuesto import ERRORES, ClaveIdempotencia, PeriodoRuta
from app.auth.dependencias import finanzas, get_session
from app.auth.seguridad import Sesion
from app.schemas import finanzas as e
from app.services import cobranza, fondos, recaudacion, tablero
from app.services.idempotencia import ejecutar_una_vez
from app.services.presupuesto import periodo_por_codigo
from app.services.proyeccion import a_json

router = APIRouter(
    prefix="/presupuesto", tags=["Presupuesto: Mesa"], dependencies=[Depends(finanzas)]
)

SesionMesa = Annotated[Sesion, Depends(finanzas)]
BD = Annotated[Session, Depends(get_session)]


def _una_vez(session: Session, sesion: Sesion, clave, operacion: str, datos, crear) -> JSONResponse:
    respuesta = ejecutar_una_vez(
        session, usuario_id=sesion.usuario_id, clave=clave, operacion=operacion,
        solicitud=datos.model_dump(mode="json"),
        crear=lambda: (status.HTTP_201_CREATED, a_json(crear())),
    )  # fmt: skip
    return JSONResponse(respuesta.contenido, status_code=respuesta.estado_http)


def _guardar(session: Session, contenido: Any) -> Any:
    session.commit()
    return a_json(contenido)


# --- Tablero y simulación -----------------------------------------------------------


@router.get("/semestres/{periodo}/tablero", responses=ERRORES)
def ver_tablero(periodo: PeriodoRuta, session: BD) -> dict:
    """KPI, proyección, cobranza por vencimiento, fondos, recaudación, flujo semanal y
    pendientes de revisión del semestre."""
    return a_json(tablero.tablero(session, periodo))


@router.get("/semestres/{periodo}/pendientes", responses=ERRORES)
def ver_pendientes(periodo: PeriodoRuta, session: BD) -> dict:
    return a_json(tablero.pendientes(session, periodo))


@router.post("/semestres/{periodo}/simulacion", responses=ERRORES)
def simular(datos: e.Simulacion, periodo: PeriodoRuta, session: BD) -> dict:
    """Proyección con cambios hipotéticos. No guarda nada."""
    return a_json(tablero.simular(session, periodo, datos.model_dump(exclude_none=True)))


# --- Cuotas -------------------------------------------------------------------------


@router.get("/semestres/{periodo}/cuotas", responses=ERRORES)
def ver_cuotas(periodo: PeriodoRuta, session: BD) -> dict:
    """La cuota de cada persona: pagado, pendiente, vencido, adeudos anteriores y saldo a
    favor. Incluye a quienes están inscritos sin cuota (no se les asigna por omisión)."""
    return a_json(cobranza.resumen_cuotas(session, periodo))


@router.post("/semestres/{periodo}/cuotas", status_code=201, responses=ERRORES)
def asignar_cuotas(datos: e.AsignarCuotas, periodo: PeriodoRuta, sesion: SesionMesa, session: BD) -> dict:
    creadas = cobranza.asignar_cuotas(
        session, periodo,
        [cobranza.CuotaNueva(c.integrante_id, c.tipo, c.monto, c.motivo) for c in datos.cuotas],
        usuario_id=sesion.usuario_id,
    )  # fmt: skip
    session.commit()
    return {"asignadas": len(creadas), "cuota_ids": [c.id for c in creadas]}


@router.get("/integrantes/{integrante_id}/estado-cuenta", responses=ERRORES)
def ver_estado_cuenta(integrante_id: int, session: BD) -> dict:
    return a_json(cobranza.estado_de_cuenta(session, integrante_id))


# --- Pagos y ajustes ----------------------------------------------------------------


@router.post("/pagos", status_code=201, responses=ERRORES)
def registrar_pago(datos: e.NuevoPago, clave: ClaveIdempotencia, sesion: SesionMesa, session: BD):
    """Pago recibido en caja: se aplica a los adeudos más antiguos; lo que sobra queda a
    favor. Repetir la misma `Idempotency-Key` no lo duplica."""

    def crear() -> dict:
        pago, aplicaciones = cobranza.registrar_pago(
            session, integrante_id=datos.integrante_id, monto=datos.monto, fecha=datos.fecha,
            referencia=datos.referencia, nota=datos.nota, usuario_id=sesion.usuario_id,
        )  # fmt: skip
        return {"pago_id": pago.id, "monto": pago.monto, "aplicaciones": aplicaciones,
                "periodo_recepcion_id": pago.periodo_recepcion_id,
                "estado_cuenta": cobranza.estado_de_cuenta(session, datos.integrante_id)["resumen"]}

    return _una_vez(session, sesion, clave, "REGISTRAR_PAGO", datos, crear)


@router.post("/pagos/{pago_id}/anulacion", responses=ERRORES)
def anular_pago(pago_id: int, datos: e.ConMotivo, sesion: SesionMesa, session: BD) -> dict:
    pago = cobranza.anular_pago(session, pago_id, motivo=datos.motivo, usuario_id=sesion.usuario_id)
    return _guardar(session, {"pago_id": pago.id, "anulado_en": pago.anulado_en})


@router.post("/integrantes/{integrante_id}/aplicacion-saldo", responses=ERRORES)
def aplicar_saldo(integrante_id: int, sesion: SesionMesa, session: BD) -> dict:
    aplicaciones = cobranza.aplicar_saldo_a_favor(
        session, integrante_id, usuario_id=sesion.usuario_id
    )
    return _guardar(session, {"aplicaciones": aplicaciones})


@router.post("/ajustes", status_code=201, responses=ERRORES)
def ajustar(datos: e.NuevoAjuste, sesion: SesionMesa, session: BD) -> dict:
    """Cancelación, corrección o redondeo de una obligación, o corrección del saldo a favor
    de un pago. Guarda el saldo anterior y el posterior; no mueve la caja."""
    ajuste = cobranza.ajustar(
        session, tipo=datos.tipo, motivo=datos.motivo, obligacion_id=datos.obligacion_id,
        pago_id=datos.pago_id, monto=datos.monto, usuario_id=sesion.usuario_id,
    )  # fmt: skip
    return _guardar(
        session,
        {"id": ajuste.id, "tipo": ajuste.tipo, "monto": ajuste.monto,
         "saldo_anterior": ajuste.saldo_anterior, "saldo_posterior": ajuste.saldo_posterior},
    )  # fmt: skip


# --- Comprobantes de pago -----------------------------------------------------------


@router.get("/comprobantes-pago", responses=ERRORES)
def listar_comprobantes_pago(
    session: BD, estado: Annotated[str | None, Query(pattern="^(PENDIENTE|VALIDADO|RECHAZADO)$")] = None
) -> list:
    return a_json(cobranza.listar_reportes(session, estado=estado))


@router.post("/comprobantes-pago/{reporte_id}/validacion", responses=ERRORES)
def validar_comprobante(reporte_id: int, datos: e.ValidarComprobante, sesion: SesionMesa, session: BD) -> dict:
    """Confirma que el dinero llegó: crea un solo pago y lo aplica."""
    reporte, pago = cobranza.validar_reporte(
        session, reporte_id, version=datos.version, nota=datos.nota, usuario_id=sesion.usuario_id
    )
    return _guardar(session, {"id": reporte.id, "estado": reporte.estado, "pago_id": pago.id})


@router.post("/comprobantes-pago/{reporte_id}/rechazo", responses=ERRORES)
def rechazar_comprobante(reporte_id: int, datos: e.ConVersionYMotivo, sesion: SesionMesa, session: BD) -> dict:
    reporte = cobranza.rechazar_reporte(
        session, reporte_id, version=datos.version, motivo=datos.motivo, usuario_id=sesion.usuario_id
    )
    return _guardar(session, {"id": reporte.id, "estado": reporte.estado})


# --- Antecedentes fuera del padrón --------------------------------------------------


@router.get("/antecedentes", responses=ERRORES)
def listar_antecedentes(session: BD) -> list:
    return a_json(cobranza.listar_saldos_historicos(session))


@router.post("/antecedentes/{saldo_id}/liga", responses=ERRORES)
def ligar_antecedente(saldo_id: int, datos: e.LigarAntecedente, sesion: SesionMesa, session: BD) -> dict:
    saldo = cobranza.ligar_saldo_historico(
        session, saldo_id, datos.integrante_id, usuario_id=sesion.usuario_id
    )
    return _guardar(session, {"id": saldo.id, "integrante_id": saldo.integrante_id, "pago_id": saldo.pago_id})


# --- Rifas --------------------------------------------------------------------------


@router.get("/semestres/{periodo}/rifas", responses=ERRORES)
def listar_rifas(periodo: PeriodoRuta, session: BD) -> list:
    return a_json(recaudacion.listar_rifas(session, periodo))


@router.post("/semestres/{periodo}/rifas", status_code=201, responses=ERRORES)
def crear_rifa(datos: e.NuevaRifa, periodo: PeriodoRuta, sesion: SesionMesa, session: BD) -> dict:
    rifa = recaudacion.crear_rifa(session, periodo, datos.model_dump(), usuario_id=sesion.usuario_id)
    session.commit()
    return a_json(recaudacion.detalle_rifa(session, rifa.id))


@router.get("/rifas/{rifa_id}", responses=ERRORES)
def ver_rifa(rifa_id: int, session: BD) -> dict:
    return a_json(recaudacion.detalle_rifa(session, rifa_id))


@router.patch("/rifas/{rifa_id}", responses=ERRORES)
def cambiar_rifa(rifa_id: int, datos: e.CambioRifa, sesion: SesionMesa, session: BD) -> dict:
    cambios = datos.model_dump(exclude={"version"}, exclude_unset=True)
    recaudacion.actualizar_rifa(
        session, rifa_id, cambios, version=datos.version, usuario_id=sesion.usuario_id
    )
    session.commit()
    return a_json(recaudacion.detalle_rifa(session, rifa_id))


@router.post("/rifas/{rifa_id}/participaciones", status_code=201, responses=ERRORES)
def asignar_participaciones(
    rifa_id: int, datos: e.AsignarParticipaciones, sesion: SesionMesa, session: BD
) -> dict:
    nuevas = recaudacion.asignar_participaciones(
        session, rifa_id, datos.integrante_ids, usuario_id=sesion.usuario_id
    )
    session.commit()
    return {"asignadas": len(nuevas), "rifa": a_json(recaudacion.detalle_rifa(session, rifa_id))}


@router.patch("/participaciones-rifa/{participacion_id}", responses=ERRORES)
def cambiar_participacion(
    participacion_id: int, datos: e.CambioParticipacion, sesion: SesionMesa, session: BD
) -> dict:
    p = recaudacion.actualizar_participacion(
        session, participacion_id, version=datos.version, usuario_id=sesion.usuario_id,
        boletos_asignados=datos.boletos_asignados, boletos_vendidos=datos.boletos_vendidos,
    )  # fmt: skip
    session.commit()
    return a_json(recaudacion.detalle_rifa(session, p.rifa_id))


@router.post("/participaciones-rifa/{participacion_id}/entregas", status_code=201, responses=ERRORES)
def entregar_rifa(
    participacion_id: int, datos: e.EntregaRifa, clave: ClaveIdempotencia, sesion: SesionMesa,
    session: BD,
):
    """Dinero de boletos vendidos: ingreso RIFA en la caja central."""

    def crear() -> dict:
        ingreso = recaudacion.registrar_entrega_rifa(
            session, participacion_id, boletos=datos.boletos, monto=datos.monto,
            fecha=datos.fecha, referencia=datos.referencia, usuario_id=sesion.usuario_id,
        )  # fmt: skip
        return {"ingreso_id": ingreso.id, "monto": ingreso.monto,
                "rifa": recaudacion.detalle_rifa(session, ingreso.rifa_id)}

    return _una_vez(session, sesion, clave, "ENTREGA_RIFA", datos, crear)


# --- Ingresos y eventos -------------------------------------------------------------


@router.get("/semestres/{periodo}/ingresos", responses=ERRORES)
def listar_ingresos(
    periodo: PeriodoRuta, session: BD,
    tipo: Annotated[str | None, Query(pattern="^(RIFA|DONATIVO|VENTA_EVENTO|OTRO)$")] = None,
) -> list:  # fmt: skip
    return a_json(recaudacion.listar_ingresos(session, periodo, tipo=tipo))


@router.post("/semestres/{periodo}/ingresos", status_code=201, responses=ERRORES)
def registrar_ingreso(
    datos: e.NuevoIngreso, periodo: PeriodoRuta, clave: ClaveIdempotencia, sesion: SesionMesa,
    session: BD,
):
    """Donativo, venta de un evento u otro ingreso, con su entrada a la caja central."""

    def crear() -> dict:
        ingreso = recaudacion.registrar_ingreso(
            session, periodo, tipo=datos.tipo, monto=datos.monto, fecha=datos.fecha,
            descripcion=datos.descripcion, referencia=datos.referencia,
            actividad_id=datos.actividad_id, comprobante_id=datos.comprobante_id,
            fondo_periodo_id=datos.fondo_periodo_id, monto_fondo=datos.monto_fondo,
            usuario_id=sesion.usuario_id,
        )  # fmt: skip
        return {"id": ingreso.id, "tipo": ingreso.tipo, "monto": ingreso.monto}

    return _una_vez(session, sesion, clave, "REGISTRAR_INGRESO", datos, crear)


@router.post("/ingresos/{ingreso_id}/anulacion", responses=ERRORES)
def anular_ingreso(ingreso_id: int, datos: e.ConMotivo, sesion: SesionMesa, session: BD) -> dict:
    ingreso = recaudacion.anular_ingreso(
        session, ingreso_id, motivo=datos.motivo, usuario_id=sesion.usuario_id
    )
    return _guardar(session, {"id": ingreso.id, "anulado_en": ingreso.anulado_en})


@router.get("/semestres/{periodo}/eventos", responses=ERRORES)
def listar_eventos(periodo: PeriodoRuta, session: BD) -> list:
    return a_json(recaudacion.listar_eventos(session, periodo))


@router.post("/semestres/{periodo}/eventos", status_code=201, responses=ERRORES)
def crear_evento(
    datos: e.NuevoEvento, periodo: PeriodoRuta, clave: ClaveIdempotencia, sesion: SesionMesa,
    session: BD,
):
    def crear() -> dict:
        evento = recaudacion.crear_evento(
            session, periodo, nombre=datos.nombre, fecha_inicio=datos.fecha_inicio,
            fecha_fin=datos.fecha_fin, usuario_id=sesion.usuario_id,
        )  # fmt: skip
        return recaudacion.detalle_evento(session, evento.id)

    return _una_vez(session, sesion, clave, "CREAR_EVENTO", datos, crear)


@router.get("/eventos/{evento_id}", responses=ERRORES)
def ver_evento(evento_id: int, session: BD) -> dict:
    return a_json(recaudacion.detalle_evento(session, evento_id))


@router.patch("/eventos/{evento_id}", responses=ERRORES)
def cambiar_evento(evento_id: int, datos: e.CambioEvento, sesion: SesionMesa, session: BD) -> dict:
    recaudacion.cambiar_evento(
        session, evento_id, version=datos.version, usuario_id=sesion.usuario_id,
        nombre=datos.nombre, fecha_inicio=datos.fecha_inicio, fecha_fin=datos.fecha_fin,
        estado=datos.estado, motivo=datos.motivo,
    )  # fmt: skip
    session.commit()
    return a_json(recaudacion.detalle_evento(session, evento_id))


# --- Fondos y responsables ----------------------------------------------------------


@router.get("/semestres/{periodo}/fondos", responses=ERRORES)
def listar_fondos(periodo: PeriodoRuta, session: BD) -> list:
    return a_json(fondos.listar_fondos(session, periodo))


@router.patch("/fondos-semestre/{fondo_periodo_id}", responses=ERRORES)
def cambiar_fondo(fondo_periodo_id: int, datos: e.CambioFondo, sesion: SesionMesa, session: BD) -> dict:
    """Asignación planeada o sobrante confirmado. Aprobado: revisión con motivo."""
    resultado = fondos.actualizar_fondo(
        session, fondo_periodo_id, version=datos.version, usuario_id=sesion.usuario_id,
        asignacion_nueva=datos.asignacion_nueva, arrastre_confirmado=datos.arrastre_confirmado,
        motivo=datos.motivo,
    )  # fmt: skip
    revision = resultado["revision"]
    session.commit()
    return a_json(
        {**fondos.detalle_fondo(session, fondo_periodo_id),
         "revision": {"numero": revision.numero, "tipo": revision.tipo} if revision else None}
    )  # fmt: skip


@router.post("/fondos-semestre/{fondo_periodo_id}/asignaciones", status_code=201, responses=ERRORES)
def asignar_a_fondo(
    fondo_periodo_id: int, datos: e.NuevaAsignacionFondo, sesion: SesionMesa, session: BD
) -> dict:
    """Asignación adicional: donativo (hasta lo recibido), reasignación o corrección."""
    recaudacion.asignar_a_fondo(
        session, fondo_periodo_id, origen=datos.origen, monto=datos.monto,
        ingreso_id=datos.ingreso_id, motivo=datos.motivo, usuario_id=sesion.usuario_id,
    )  # fmt: skip
    cobranza.confirmar_reglas(session)
    session.commit()
    return a_json(fondos.detalle_fondo(session, fondo_periodo_id))


@router.post("/fondos/{fondo_id}/responsables", status_code=201, responses=ERRORES)
def asignar_responsable(fondo_id: int, datos: e.NuevoResponsable, sesion: SesionMesa, session: BD) -> dict:
    r = fondos.asignar_responsable(session, fondo_id, datos.integrante_id, usuario_id=sesion.usuario_id)
    return _guardar(session, {"id": r.id, "fondo_id": r.fondo_id, "integrante_id": r.integrante_id})


@router.post("/responsables/{responsable_id}/retiro", responses=ERRORES)
def retirar_responsable(responsable_id: int, datos: e.ConMotivo, sesion: SesionMesa, session: BD) -> dict:
    r = fondos.retirar_responsable(
        session, responsable_id, motivo=datos.motivo, usuario_id=sesion.usuario_id
    )
    return _guardar(session, {"id": r.id, "hasta": r.hasta})


@router.post("/fondos-semestre/{fondo_periodo_id}/custodia", status_code=201, responses=ERRORES)
def mover_custodia(
    fondo_periodo_id: int, datos: e.MovimientoCustodia, clave: ClaveIdempotencia,
    sesion: SesionMesa, session: BD,
):
    """Entrega de efectivo a un responsable o su devolución. No es gasto."""

    def crear() -> dict:
        movimiento = fondos.mover_custodia(
            session, tipo=datos.tipo, fondo_periodo_id=fondo_periodo_id,
            custodio_id=datos.custodio_id, monto=datos.monto, fecha=datos.fecha,
            referencia=datos.referencia, nota=datos.nota, usuario_id=sesion.usuario_id,
        )  # fmt: skip
        return {"movimiento_id": movimiento.id, "tipo": movimiento.tipo, "monto": movimiento.monto}

    return _una_vez(session, sesion, clave, "MOVER_CUSTODIA", datos, crear)


@router.post("/movimientos-caja/{movimiento_id}/reverso", status_code=201, responses=ERRORES)
def revertir_movimiento(movimiento_id: int, datos: e.ConMotivo, sesion: SesionMesa, session: BD) -> dict:
    reverso = fondos.revertir_movimiento(
        session, movimiento_id, motivo=datos.motivo, usuario_id=sesion.usuario_id
    )
    return _guardar(session, {"reverso_id": reverso.id})


# --- Gastos y reembolsos ------------------------------------------------------------


@router.get("/semestres/{periodo}/gastos", responses=ERRORES)
def listar_gastos(
    periodo: PeriodoRuta, session: BD,
    categoria: Annotated[str | None, Query(pattern="^[A-Z_]+$")] = None,
    comprobacion: Annotated[str | None, Query(pattern="^(PENDIENTE|COMPROBADO)$")] = None,
) -> list:  # fmt: skip
    return a_json(fondos.listar_gastos(session, periodo, categoria=categoria, comprobacion=comprobacion))


@router.post("/semestres/{periodo}/gastos", status_code=201, responses=ERRORES)
def registrar_gasto(
    datos: e.NuevoGasto, periodo: PeriodoRuta, clave: ClaveIdempotencia, sesion: SesionMesa,
    session: BD,
):
    """Gasto con sus asignaciones (fondos, evento o gasto operativo) y su egreso."""

    def crear() -> dict:
        gasto = fondos.registrar_gasto(
            session, periodo, categoria=datos.categoria, monto=datos.monto, fecha=datos.fecha,
            descripcion=datos.descripcion, proveedor=datos.proveedor,
            destinos=[fondos.Destino(**d.model_dump()) for d in datos.asignaciones],
            cuenta=datos.cuenta, custodio_id=datos.custodio_id,
            comprobante_id=datos.comprobante_id, referencia=datos.referencia,
            usuario_id=sesion.usuario_id,
        )  # fmt: skip
        return {"id": gasto.id, "monto": gasto.monto, "comprobacion": gasto.comprobacion}

    return _una_vez(session, sesion, clave, "REGISTRAR_GASTO", datos, crear)


@router.post("/gastos/{gasto_id}/comprobacion", responses=ERRORES)
def comprobar_gasto(gasto_id: int, datos: e.ConVersion, sesion: SesionMesa, session: BD) -> dict:
    gasto = fondos.comprobar_gasto(session, gasto_id, version=datos.version, usuario_id=sesion.usuario_id)
    return _guardar(session, {"id": gasto.id, "comprobacion": gasto.comprobacion, "version": gasto.version})


@router.post("/gastos/{gasto_id}/anulacion", responses=ERRORES)
def anular_gasto(gasto_id: int, datos: e.ConVersionYMotivo, sesion: SesionMesa, session: BD) -> dict:
    gasto = fondos.anular_gasto(
        session, gasto_id, version=datos.version, motivo=datos.motivo, usuario_id=sesion.usuario_id
    )
    return _guardar(session, {"id": gasto.id, "anulado_en": gasto.anulado_en})


@router.get("/reembolsos", responses=ERRORES)
def listar_reembolsos(
    session: BD,
    estado: Annotated[str | None, Query(pattern="^(PENDIENTE|APROBADO|RECHAZADO|PAGADO)$")] = None,
    periodo: Annotated[str | None, Query(pattern=r"^[OP]\d{2}$")] = None,
) -> list:
    periodo_id = periodo_por_codigo(session, periodo).id if periodo else None
    return a_json(fondos.listar_reembolsos(session, estado=estado, periodo_id=periodo_id))


@router.post("/reembolsos/{reembolso_id}/aprobacion", responses=ERRORES)
def aprobar_reembolso(reembolso_id: int, datos: e.ConVersion, sesion: SesionMesa, session: BD) -> dict:
    r = fondos.aprobar_reembolso(session, reembolso_id, version=datos.version, usuario_id=sesion.usuario_id)
    return _guardar(session, {"id": r.id, "estado": r.estado, "version": r.version})


@router.post("/reembolsos/{reembolso_id}/rechazo", responses=ERRORES)
def rechazar_reembolso(reembolso_id: int, datos: e.ConVersionYMotivo, sesion: SesionMesa, session: BD) -> dict:
    r = fondos.rechazar_reembolso(
        session, reembolso_id, version=datos.version, motivo=datos.motivo, usuario_id=sesion.usuario_id
    )
    return _guardar(session, {"id": r.id, "estado": r.estado, "version": r.version})


@router.post("/reembolsos/{reembolso_id}/pago", status_code=201, responses=ERRORES)
def pagar_reembolso(
    reembolso_id: int, datos: e.PagoReembolso, clave: ClaveIdempotencia, sesion: SesionMesa,
    session: BD,
):
    def crear() -> dict:
        r, gasto = fondos.pagar_reembolso(
            session, reembolso_id, version=datos.version, fecha=datos.fecha,
            referencia=datos.referencia, usuario_id=sesion.usuario_id,
        )  # fmt: skip
        return {"id": r.id, "estado": r.estado, "gasto_id": gasto.id}

    return _una_vez(session, sesion, clave, "PAGAR_REEMBOLSO", datos, crear)


# --- Libro de caja ------------------------------------------------------------------


@router.get("/semestres/{periodo}/caja", responses=ERRORES)
def ver_caja(
    periodo: PeriodoRuta, session: BD,
    desde: date | None = None, hasta: date | None = None,
    tipo: Annotated[str | None, Query(pattern="^(INGRESO|EGRESO|ENTREGA|DEVOLUCION)$")] = None,
    cuenta: Annotated[str | None, Query(pattern="^(CENTRAL|CUSTODIA)$")] = None,
) -> dict:  # fmt: skip
    return a_json(fondos.libro_caja(session, periodo, desde=desde, hasta=hasta, tipo=tipo, cuenta=cuenta))


@router.post("/semestres/{periodo}/apertura-caja", status_code=201, responses=ERRORES)
def confirmar_apertura(datos: e.AperturaCaja, periodo: PeriodoRuta, sesion: SesionMesa, session: BD) -> dict:
    """Saldo inicial de caja confirmado por Mesa (una sola vez por semestre)."""
    fondos.confirmar_apertura(
        session, periodo, saldo_general_inicial=datos.saldo_general_inicial,
        saldo_central=datos.saldo_central, saldo_custodia=datos.saldo_custodia,
        referencia=datos.referencia, usuario_id=sesion.usuario_id,
    )  # fmt: skip
    session.commit()
    return a_json(fondos.libro_caja(session, periodo))


