"""Rifas, donativos, eventos de recaudación y otros ingresos (etapa 8).

- Una rifa no genera deuda: cada participación guarda boletos asignados y vendidos, y su
  cumplimiento (PENDIENTE, PARCIAL, CUMPLIDO). Solo el dinero entregado es ingreso.
- Todo ingreso entra a la caja con un movimiento; anular deja un reverso, no borra.
- Un donativo entra a la caja general y después se puede asignar a un fondo
  (`asignaciones_fondo`), nunca por más de lo recibido.
- Un evento de recaudación es una `actividad`; su resultado (ventas − insumos) se calcula.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import (
    Actividad,
    AsignacionFondo,
    AsignacionGasto,
    Gasto,
    Ingreso,
    Integrante,
    IntegrantePeriodo,
    MovimientoCaja,
    Periodo,
    Rifa,
    RifaParticipacion,
)
from app.models.enums import EstadoRifaParticipacion
from app.services.auditoria import registrar_auditoria
from app.services.brigadas import personas_con_puntos
from app.services.cobranza import (
    _motivo,
    _reverso,
    comprobante_libre,
    confirmar_reglas,
    exigir_fecha_pasada,
)
from app.services.errores import ConflictoError, NoEncontradoError, ReglaDeNegocioError
from app.services.presupuesto import (
    ahora,
    es_base_demo,
    exigir_finanzas_abiertas,
    exigir_version,
    periodo_por_codigo,
    tocar,
)
from app.services.proyeccion import CERO, dinero, presupuesto_de

ESTADOS_RIFA = ("BORRADOR", "PUBLICADA", "CERRADA", "CANCELADA")


def _semestre_abierto(session: Session, codigo: str) -> Periodo:
    periodo = periodo_por_codigo(session, codigo)
    exigir_finanzas_abiertas(presupuesto_de(session, periodo.id))
    return periodo


def _estado_participacion(asignados: int, vendidos: int | None) -> str:
    if vendidos and vendidos >= asignados:
        return EstadoRifaParticipacion.CUMPLIDO
    return EstadoRifaParticipacion.PARCIAL if vendidos else EstadoRifaParticipacion.PENDIENTE


# --- Rifas --------------------------------------------------------------------------


def _resumen_rifa(session: Session, rifa: Rifa) -> dict[str, Any]:
    participaciones = session.execute(
        select(
            func.count(),
            func.count().filter(RifaParticipacion.cumplimiento_historico),
            func.coalesce(func.sum(RifaParticipacion.boletos_asignados), 0),
            func.coalesce(func.sum(RifaParticipacion.boletos_vendidos), 0),
        ).where(RifaParticipacion.rifa_id == rifa.id)
    ).one()
    por_estado = dict(
        session.execute(
            select(RifaParticipacion.estado, func.count())
            .where(RifaParticipacion.rifa_id == rifa.id)
            .group_by(RifaParticipacion.estado)
        ).all()
    )
    recaudado = session.scalar(
        select(func.coalesce(func.sum(Ingreso.monto), 0)).where(
            Ingreso.rifa_id == rifa.id, Ingreso.anulado_en.is_(None)
        )
    )
    total, historicas, asignados, vendidos = participaciones
    con_dinero = total - historicas
    esperado = (
        rifa.meta_recaudacion
        if rifa.meta_recaudacion is not None
        else rifa.boletos_por_integrante * rifa.precio_boleto * con_dinero
    )
    return {
        "id": rifa.id,
        "codigo": rifa.codigo,
        "nombre": rifa.nombre,
        "estado": rifa.estado,
        "boletos_por_integrante": rifa.boletos_por_integrante,
        "precio_boleto": dinero(rifa.precio_boleto),
        "fecha_anuncio": rifa.fecha_anuncio,
        "fecha_limite": rifa.fecha_limite,
        "fecha_sorteo": rifa.fecha_sorteo,
        "meta_recaudacion": dinero(rifa.meta_recaudacion) if rifa.meta_recaudacion else None,
        "version": rifa.version,
        "participaciones": total,
        "cumplimiento_historico": historicas,
        "boletos_asignados": int(asignados),
        "boletos_vendidos": int(vendidos),
        "esperado": dinero(esperado),
        "recaudado": dinero(recaudado),
        "por_estado": {e: por_estado.get(e, 0) for e in ("PENDIENTE", "PARCIAL", "CUMPLIDO")},
    }


def listar_rifas(session: Session, codigo: str) -> list[dict[str, Any]]:
    periodo = periodo_por_codigo(session, codigo)
    return [
        _resumen_rifa(session, r)
        for r in session.scalars(
            select(Rifa).where(Rifa.periodo_id == periodo.id).order_by(Rifa.codigo)
        )
    ]


def detalle_rifa(session: Session, rifa_id: int) -> dict[str, Any]:
    rifa = session.get(Rifa, rifa_id)
    if rifa is None:
        raise NoEncontradoError("No existe la rifa")
    entregado = (
        select(Ingreso.rifa_participacion_id, func.sum(Ingreso.monto).label("monto"))
        .where(Ingreso.rifa_id == rifa.id, Ingreso.anulado_en.is_(None))
        .group_by(Ingreso.rifa_participacion_id)
        .subquery()
    )
    participaciones = [
        {"id": p.id, "integrante_id": p.integrante_id, "nombre": nombre,
         "boletos_asignados": p.boletos_asignados, "boletos_vendidos": p.boletos_vendidos,
         "estado": p.estado, "cumplimiento_historico": p.cumplimiento_historico,
         "entregado": dinero(monto), "esperado": dinero(p.boletos_asignados * rifa.precio_boleto),
         "version": p.version}
        for p, nombre, monto in session.execute(
            select(RifaParticipacion, Integrante.nombre, entregado.c.monto)
            .join(Integrante, Integrante.id == RifaParticipacion.integrante_id)
            .outerjoin(entregado, entregado.c.rifa_participacion_id == RifaParticipacion.id)
            .where(RifaParticipacion.rifa_id == rifa.id)
            .order_by(Integrante.nombre)
        )
    ]  # fmt: skip
    return {**_resumen_rifa(session, rifa), "detalle": participaciones}


def _validar_fechas_rifa(anuncio: date | None, limite: date | None, sorteo: date | None) -> None:
    if anuncio and limite and limite < anuncio:
        raise ReglaDeNegocioError("La fecha límite va después del anuncio")
    if limite and sorteo and sorteo < limite:
        raise ReglaDeNegocioError("El sorteo va después de la fecha límite")


def crear_rifa(session: Session, codigo_periodo: str, datos: dict[str, Any], *, usuario_id: int) -> Rifa:
    periodo = _semestre_abierto(session, codigo_periodo)
    _validar_fechas_rifa(datos.get("fecha_anuncio"), datos.get("fecha_limite"), datos.get("fecha_sorteo"))
    if session.scalar(
        select(Rifa.id).where(Rifa.periodo_id == periodo.id, Rifa.codigo == datos["codigo"])
    ):
        raise ConflictoError(f"Ya existe la rifa {datos['codigo']} en {codigo_periodo}")
    rifa = Rifa(periodo_id=periodo.id, creado_por=usuario_id, **datos)
    session.add(rifa)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="CREAR_RIFA", entidad="rifas", entidad_id=rifa.id,
        despues={k: str(v) if v is not None else None for k, v in datos.items()},
    )  # fmt: skip
    return rifa


def actualizar_rifa(
    session: Session, rifa_id: int, cambios: dict[str, Any], *, version: int, usuario_id: int
) -> Rifa:
    rifa = session.scalar(select(Rifa).where(Rifa.id == rifa_id).with_for_update())
    if rifa is None:
        raise NoEncontradoError("No existe la rifa")
    exigir_version(rifa, version)
    exigir_finanzas_abiertas(presupuesto_de(session, rifa.periodo_id))
    if "estado" in cambios and cambios["estado"] not in ESTADOS_RIFA:
        raise ReglaDeNegocioError("Estado de rifa desconocido")
    final = {
        k: cambios.get(k, getattr(rifa, k)) for k in ("fecha_anuncio", "fecha_limite", "fecha_sorteo")
    }
    _validar_fechas_rifa(final["fecha_anuncio"], final["fecha_limite"], final["fecha_sorteo"])
    if "precio_boleto" in cambios and cambios["precio_boleto"] != rifa.precio_boleto:
        if session.scalar(select(Ingreso.id).where(Ingreso.rifa_id == rifa.id).limit(1)):
            raise ReglaDeNegocioError("La rifa ya tiene dinero entregado: el precio no cambia")
    antes = {k: str(getattr(rifa, k)) for k in cambios}
    for campo, valor in cambios.items():
        setattr(rifa, campo, valor)
    if "boletos_por_integrante" in cambios:
        # Las participaciones sin boletos vendidos siguen el nuevo número de boletos.
        for p in session.scalars(
            select(RifaParticipacion).where(
                RifaParticipacion.rifa_id == rifa.id,
                RifaParticipacion.cumplimiento_historico.is_(False),
                RifaParticipacion.boletos_vendidos.is_(None),
            )
        ):
            p.boletos_asignados = rifa.boletos_por_integrante
            tocar(p, usuario_id)
    tocar(rifa, usuario_id)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="ACTUALIZAR_RIFA", entidad="rifas",
        entidad_id=rifa.id, antes=antes, despues={k: str(v) for k, v in cambios.items()},
    )  # fmt: skip
    return rifa


def asignar_participaciones(
    session: Session, rifa_id: int, integrante_ids: list[int] | None, *, usuario_id: int
) -> list[RifaParticipacion]:
    """Sin lista: a todos los integrantes activos del semestre que aún no participan."""
    rifa = session.get(Rifa, rifa_id)
    if rifa is None:
        raise NoEncontradoError("No existe la rifa")
    exigir_finanzas_abiertas(presupuesto_de(session, rifa.periodo_id))
    if rifa.estado == "CANCELADA":
        raise ReglaDeNegocioError("La rifa está cancelada")
    consulta = (
        select(Integrante.id)
        .join(IntegrantePeriodo, IntegrantePeriodo.integrante_id == Integrante.id)
        .where(IntegrantePeriodo.periodo_id == rifa.periodo_id, Integrante.activo)
    )
    if integrante_ids is not None:
        consulta = consulta.where(Integrante.id.in_(integrante_ids))
    candidatos = set(session.scalars(consulta))
    if integrante_ids is not None and set(integrante_ids) - candidatos:
        raise ReglaDeNegocioError("Solo participan integrantes activos inscritos en el semestre")
    ya = set(
        session.scalars(
            select(RifaParticipacion.integrante_id).where(RifaParticipacion.rifa_id == rifa.id)
        )
    )
    nuevas = [
        RifaParticipacion(
            rifa_id=rifa.id, integrante_id=i, boletos_asignados=rifa.boletos_por_integrante,
            creado_por=usuario_id,
        )
        for i in sorted(candidatos - ya)
    ]
    session.add_all(nuevas)
    session.flush()
    if nuevas:
        registrar_auditoria(
            session, usuario_id=usuario_id, accion="ASIGNAR_RIFA", entidad="rifas",
            entidad_id=rifa.id, despues={"participaciones": len(nuevas)},
        )  # fmt: skip
    return nuevas


def _participacion(session: Session, participacion_id: int) -> tuple[RifaParticipacion, Rifa]:
    fila = session.execute(
        select(RifaParticipacion, Rifa)
        .join(Rifa, Rifa.id == RifaParticipacion.rifa_id)
        .where(RifaParticipacion.id == participacion_id)
        .with_for_update(of=RifaParticipacion)
    ).one_or_none()
    if fila is None:
        raise NoEncontradoError("No existe la participación")
    participacion, rifa = fila
    if participacion.cumplimiento_historico:
        raise ReglaDeNegocioError("Es un cumplimiento histórico: no se modifica")
    exigir_finanzas_abiertas(presupuesto_de(session, rifa.periodo_id))
    return participacion, rifa


def actualizar_participacion(
    session: Session,
    participacion_id: int,
    *,
    version: int,
    usuario_id: int,
    boletos_asignados: int | None = None,
    boletos_vendidos: int | None = None,
) -> RifaParticipacion:
    participacion, _ = _participacion(session, participacion_id)
    exigir_version(participacion, version)
    antes = {"asignados": participacion.boletos_asignados, "vendidos": participacion.boletos_vendidos}
    if boletos_asignados is not None:
        participacion.boletos_asignados = boletos_asignados
    if boletos_vendidos is not None:
        participacion.boletos_vendidos = boletos_vendidos
    participacion.estado = _estado_participacion(
        participacion.boletos_asignados, participacion.boletos_vendidos
    )
    tocar(participacion, usuario_id)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="ACTUALIZAR_PARTICIPACION_RIFA",
        entidad="rifa_participaciones", entidad_id=participacion.id, antes=antes,
        despues={"asignados": participacion.boletos_asignados,
                 "vendidos": participacion.boletos_vendidos, "estado": participacion.estado},
    )  # fmt: skip
    return participacion


def registrar_entrega_rifa(
    session: Session,
    participacion_id: int,
    *,
    boletos: int,
    monto: Decimal | None,
    fecha: date,
    referencia: str | None,
    usuario_id: int,
) -> Ingreso:
    """Dinero de boletos vendidos que entrega una persona: ingreso RIFA en la caja central.
    Suma los boletos a los vendidos y recalcula el cumplimiento."""
    participacion, rifa = _participacion(session, participacion_id)
    if boletos <= 0:
        raise ReglaDeNegocioError("Indica cuántos boletos cubre la entrega")
    monto = dinero(monto if monto is not None else rifa.precio_boleto * boletos)
    if monto <= 0:
        raise ReglaDeNegocioError("El monto debe ser mayor que 0")
    exigir_fecha_pasada(fecha)
    nombre = session.scalar(select(Integrante.nombre).where(Integrante.id == participacion.integrante_id))
    ingreso = _ingreso(
        session, tipo="RIFA", monto=monto, fecha=fecha, periodo_id=rifa.periodo_id,
        descripcion=f"Rifa {rifa.codigo}: {boletos} boleto(s) de {nombre}"[:500],
        referencia=referencia, usuario_id=usuario_id, rifa_id=rifa.id,
        rifa_participacion_id=participacion.id,
    )  # fmt: skip
    participacion.boletos_vendidos = (participacion.boletos_vendidos or 0) + boletos
    participacion.estado = _estado_participacion(
        participacion.boletos_asignados, participacion.boletos_vendidos
    )
    tocar(participacion, usuario_id)
    session.flush()
    confirmar_reglas(session)
    return ingreso


# --- Ingresos -----------------------------------------------------------------------


def _ingreso(
    session: Session,
    *,
    tipo: str,
    monto: Decimal,
    fecha: date,
    periodo_id: int | None,
    descripcion: str,
    referencia: str | None,
    usuario_id: int,
    comprobante_id: int | None = None,
    **ligas: Any,
) -> Ingreso:
    simulado = es_base_demo(session)
    ingreso = Ingreso(
        tipo=tipo, monto=monto, fecha=fecha, periodo_id=periodo_id, descripcion=descripcion,
        comprobante_id=comprobante_id, creado_por=usuario_id, simulado=simulado, **ligas,
    )  # fmt: skip
    session.add(ingreso)
    session.flush()
    session.add(
        MovimientoCaja(
            fecha=fecha, periodo_id=periodo_id, tipo="INGRESO", monto=monto, cuenta="CENTRAL",
            ingreso_id=ingreso.id, referencia=referencia, nota=descripcion[:500],
            creado_por=usuario_id, simulado=simulado,
        )  # fmt: skip
    )
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="REGISTRAR_INGRESO", entidad="ingresos",
        entidad_id=ingreso.id, despues={"tipo": tipo, "monto": str(monto), "fecha": fecha.isoformat()},
    )  # fmt: skip
    return ingreso


def registrar_ingreso(
    session: Session,
    codigo_periodo: str,
    *,
    tipo: str,
    monto: Decimal,
    fecha: date,
    descripcion: str,
    referencia: str | None,
    usuario_id: int,
    actividad_id: int | None = None,
    comprobante_id: int | None = None,
    fondo_periodo_id: int | None = None,
    monto_fondo: Decimal | None = None,
) -> Ingreso:
    """Donativo, venta de un evento u otro ingreso. Un donativo se puede asignar de una
    vez a un fondo, por una parte o por todo lo recibido."""
    if tipo not in ("DONATIVO", "VENTA_EVENTO", "OTRO"):
        raise ReglaDeNegocioError("Tipo de ingreso no válido (las rifas van por su participación)")
    periodo = _semestre_abierto(session, codigo_periodo)
    if monto <= 0:
        raise ReglaDeNegocioError("El monto debe ser mayor que 0")
    exigir_fecha_pasada(fecha)
    if not descripcion.strip():
        raise ReglaDeNegocioError("Describe el ingreso")
    if tipo == "VENTA_EVENTO":
        evento = session.get(Actividad, actividad_id) if actividad_id else None
        if evento is None or evento.tipo != "EVENTO_RECAUDACION" or evento.periodo_id != periodo.id:
            raise ReglaDeNegocioError("Indica un evento de recaudación del semestre")
        if evento.estado == "CANCELADA":
            raise ReglaDeNegocioError("El evento está cancelado")
    elif actividad_id is not None:
        raise ReglaDeNegocioError("Solo las ventas de un evento se ligan a una actividad")
    if fondo_periodo_id is not None and tipo != "DONATIVO":
        raise ReglaDeNegocioError("Solo un donativo se asigna a un fondo")
    if comprobante_id is not None:
        comprobante_libre(session, comprobante_id)
    ingreso = _ingreso(
        session, tipo=tipo, monto=dinero(monto), fecha=fecha, periodo_id=periodo.id,
        descripcion=descripcion.strip(), referencia=referencia, usuario_id=usuario_id,
        comprobante_id=comprobante_id, actividad_id=actividad_id,
    )  # fmt: skip
    if fondo_periodo_id is not None:
        asignar_a_fondo(
            session, fondo_periodo_id, origen="DONATIVO", monto=monto_fondo or ingreso.monto,
            ingreso_id=ingreso.id, motivo=f"Donativo: {descripcion.strip()}"[:500],
            usuario_id=usuario_id,
        )  # fmt: skip
    confirmar_reglas(session)
    return ingreso


def anular_ingreso(session: Session, ingreso_id: int, *, motivo: str, usuario_id: int) -> Ingreso:
    ingreso = session.get(Ingreso, ingreso_id)
    if ingreso is None:
        raise NoEncontradoError("No existe el ingreso")
    if ingreso.anulado_en is not None:
        raise ConflictoError("El ingreso ya estaba anulado")
    if ingreso.periodo_id is not None:
        exigir_finanzas_abiertas(presupuesto_de(session, ingreso.periodo_id))
    asignado = session.scalar(
        select(func.coalesce(func.sum(AsignacionFondo.monto), 0)).where(
            AsignacionFondo.ingreso_id == ingreso.id
        )
    )
    if asignado:
        raise ReglaDeNegocioError(
            "El donativo ya se asignó a un fondo; corrige primero la asignación"
        )
    motivo = _motivo(motivo)
    session.execute(
        update(Ingreso)
        .where(Ingreso.id == ingreso.id)
        .values(anulado_en=ahora(), anulado_por=usuario_id, motivo_anulacion=motivo)
    )
    original = session.scalar(
        select(MovimientoCaja).where(
            MovimientoCaja.ingreso_id == ingreso.id, MovimientoCaja.revierte_id.is_(None)
        )
    )
    if original is not None:
        session.add(_reverso(original, usuario_id, motivo))
    if ingreso.rifa_participacion_id is not None:
        # La entrega deja de contar: se recalcula el cumplimiento con lo que queda.
        participacion = session.get(RifaParticipacion, ingreso.rifa_participacion_id)
        rifa = session.get(Rifa, ingreso.rifa_id)
        boletos = int(ingreso.monto / rifa.precio_boleto) if rifa else 0
        participacion.boletos_vendidos = max(0, (participacion.boletos_vendidos or 0) - boletos) or None
        participacion.estado = _estado_participacion(
            participacion.boletos_asignados, participacion.boletos_vendidos
        )
        tocar(participacion, usuario_id)
    session.flush()
    session.refresh(ingreso)
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="ANULAR_INGRESO", entidad="ingresos",
        entidad_id=ingreso.id, despues={"motivo": motivo},
    )  # fmt: skip
    confirmar_reglas(session)
    return ingreso


def listar_ingresos(
    session: Session, codigo: str, *, tipo: str | None = None
) -> list[dict[str, Any]]:
    periodo = periodo_por_codigo(session, codigo)
    asignado = (
        select(AsignacionFondo.ingreso_id, func.sum(AsignacionFondo.monto).label("monto"))
        .where(AsignacionFondo.ingreso_id.is_not(None))
        .group_by(AsignacionFondo.ingreso_id)
        .subquery()
    )
    consulta = (
        select(Ingreso, Actividad.nombre, asignado.c.monto)
        .outerjoin(Actividad, Actividad.id == Ingreso.actividad_id)
        .outerjoin(asignado, asignado.c.ingreso_id == Ingreso.id)
        .where(Ingreso.periodo_id == periodo.id)
        .order_by(Ingreso.fecha.desc(), Ingreso.id.desc())
    )
    if tipo:
        consulta = consulta.where(Ingreso.tipo == tipo)
    return [
        {"id": i.id, "tipo": i.tipo, "monto": dinero(i.monto), "fecha": i.fecha,
         "descripcion": i.descripcion, "rifa_id": i.rifa_id, "actividad_id": i.actividad_id,
         "evento": evento, "comprobante_id": i.comprobante_id,
         "asignado_a_fondos": dinero(monto), "anulado": i.anulado_en is not None,
         "motivo_anulacion": i.motivo_anulacion, "creado_en": i.creado_en,
         "simulado": i.simulado}
        for i, evento, monto in session.execute(consulta)
    ]  # fmt: skip


def asignar_a_fondo(
    session: Session,
    fondo_periodo_id: int,
    *,
    origen: str,
    monto: Decimal,
    motivo: str,
    usuario_id: int,
    ingreso_id: int | None = None,
) -> AsignacionFondo:
    """Asignación adicional a un fondo. Un donativo, positiva y hasta lo recibido; una
    reasignación o corrección, con signo, sin dejar el fondo con disponible negativo."""
    from app.services.fondos import metricas_fondo  # evita importación circular

    from app.models import FondoPeriodo

    fondo = session.get(FondoPeriodo, fondo_periodo_id)
    if fondo is None:
        raise NoEncontradoError("No existe el fondo del semestre")
    exigir_finanzas_abiertas(presupuesto_de(session, fondo.periodo_id))
    monto = dinero(monto)
    if monto == 0:
        raise ReglaDeNegocioError("El monto no puede ser 0")
    if origen == "DONATIVO":
        ingreso = session.get(Ingreso, ingreso_id) if ingreso_id else None
        if ingreso is None or ingreso.tipo != "DONATIVO" or ingreso.anulado_en is not None:
            raise ReglaDeNegocioError("Indica un donativo vigente")
        ya = session.scalar(
            select(func.coalesce(func.sum(AsignacionFondo.monto), 0)).where(
                AsignacionFondo.ingreso_id == ingreso.id
            )
        )
        if monto < 0 or Decimal(ya) + monto > ingreso.monto:
            raise ReglaDeNegocioError("El donativo no alcanza para esa asignación")
    elif origen in ("REASIGNACION", "CORRECCION"):
        if ingreso_id is not None:
            raise ReglaDeNegocioError("Solo un donativo se liga a un ingreso")
        if monto < 0 and metricas_fondo(session, fondo_periodo_id)["disponible"] + monto < 0:
            raise ReglaDeNegocioError("El fondo quedaría con disponible negativo")
    else:
        raise ReglaDeNegocioError("Origen de asignación no válido")
    asignacion = AsignacionFondo(
        fondo_periodo_id=fondo_periodo_id, monto=monto, origen=origen, ingreso_id=ingreso_id,
        motivo=_motivo(motivo), creado_por=usuario_id, simulado=es_base_demo(session),
    )  # fmt: skip
    session.add(asignacion)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="ASIGNAR_A_FONDO", entidad="asignaciones_fondo",
        entidad_id=asignacion.id,
        despues={"fondo_periodo_id": fondo_periodo_id, "origen": origen, "monto": str(monto)},
    )  # fmt: skip
    return asignacion


# --- Eventos de recaudación ---------------------------------------------------------


def _evento(session: Session, evento_id: int) -> Actividad:
    evento = session.scalar(select(Actividad).where(Actividad.id == evento_id).with_for_update())
    if evento is None or evento.tipo != "EVENTO_RECAUDACION":
        raise NoEncontradoError("No existe el evento")
    return evento


def resumen_evento(session: Session, evento: Actividad) -> dict[str, Any]:
    ventas = session.scalar(
        select(func.coalesce(func.sum(Ingreso.monto), 0)).where(
            Ingreso.actividad_id == evento.id, Ingreso.anulado_en.is_(None)
        )
    )
    insumos = session.scalar(
        select(func.coalesce(func.sum(AsignacionGasto.monto), 0))
        .join(Gasto, Gasto.id == AsignacionGasto.gasto_id)
        .where(AsignacionGasto.actividad_id == evento.id, Gasto.anulado_en.is_(None))
    )
    con_puntos = sum(personas_con_puntos(session, evento.id, ("EVENTO_RECAUDACION",)).values())
    return {
        "id": evento.id,
        "nombre": evento.nombre,
        "fecha_inicio": evento.fecha_inicio,
        "fecha_fin": evento.fecha_fin,
        "estado": evento.estado,
        "motivo_cancelacion": evento.motivo_cancelacion,
        "version": evento.version,
        "ventas": dinero(ventas),
        "insumos": dinero(insumos),
        "resultado": dinero(Decimal(ventas) - Decimal(insumos)),
        "personas_con_puntos": con_puntos,
        "simulado": evento.simulado,
    }


def listar_eventos(session: Session, codigo: str) -> list[dict[str, Any]]:
    periodo = periodo_por_codigo(session, codigo)
    return [
        resumen_evento(session, e)
        for e in session.scalars(
            select(Actividad)
            .where(Actividad.periodo_id == periodo.id, Actividad.tipo == "EVENTO_RECAUDACION")
            .order_by(Actividad.fecha_inicio, Actividad.id)
        )
    ]


def crear_evento(
    session: Session, codigo: str, *, nombre: str, fecha_inicio: date, fecha_fin: date,
    usuario_id: int,
) -> Actividad:
    periodo = _semestre_abierto(session, codigo)
    if not nombre.strip():
        raise ReglaDeNegocioError("El nombre del evento es obligatorio")
    if fecha_fin < fecha_inicio:
        raise ReglaDeNegocioError("La fecha final va después de la inicial")
    evento = Actividad(
        periodo_id=periodo.id, tipo="EVENTO_RECAUDACION", nombre=nombre.strip(),
        fecha_inicio=fecha_inicio, fecha_fin=fecha_fin, creado_por=usuario_id,
        actualizado_por=usuario_id, simulado=es_base_demo(session),
    )  # fmt: skip
    session.add(evento)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="CREAR_EVENTO", entidad="actividades",
        entidad_id=evento.id, despues={"nombre": evento.nombre, "fecha": fecha_inicio.isoformat()},
    )  # fmt: skip
    return evento


def cambiar_evento(
    session: Session,
    evento_id: int,
    *,
    version: int,
    usuario_id: int,
    nombre: str | None = None,
    fecha_inicio: date | None = None,
    fecha_fin: date | None = None,
    estado: str | None = None,
    motivo: str | None = None,
) -> Actividad:
    evento = _evento(session, evento_id)
    exigir_version(evento, version)
    exigir_finanzas_abiertas(presupuesto_de(session, evento.periodo_id))
    if evento.estado == "CANCELADA":
        raise ReglaDeNegocioError("El evento está cancelado")
    if nombre is not None:
        if not nombre.strip():
            raise ReglaDeNegocioError("El nombre del evento es obligatorio")
        evento.nombre = nombre.strip()
    evento.fecha_inicio = fecha_inicio or evento.fecha_inicio
    evento.fecha_fin = fecha_fin or evento.fecha_fin
    if evento.fecha_fin < evento.fecha_inicio:
        raise ReglaDeNegocioError("La fecha final va después de la inicial")
    if estado == "CANCELADA":
        hay_dinero = session.scalar(
            select(Ingreso.id).where(Ingreso.actividad_id == evento.id, Ingreso.anulado_en.is_(None)).limit(1)
        ) or session.scalar(
            select(AsignacionGasto.id)
            .join(Gasto, Gasto.id == AsignacionGasto.gasto_id)
            .where(AsignacionGasto.actividad_id == evento.id, Gasto.anulado_en.is_(None))
            .limit(1)
        )
        if hay_dinero:
            raise ReglaDeNegocioError("El evento tiene ventas o gastos; anúlalos antes de cancelarlo")
        evento.estado, evento.motivo_cancelacion = "CANCELADA", _motivo(motivo)
    elif estado == "REALIZADA":
        evento.estado = "REALIZADA"
    elif estado is not None:
        raise ReglaDeNegocioError("Estado de evento no válido")
    tocar(evento, usuario_id)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="ACTUALIZAR_EVENTO", entidad="actividades",
        entidad_id=evento.id, despues={"estado": evento.estado, "nombre": evento.nombre},
    )  # fmt: skip
    return evento


def detalle_evento(session: Session, evento_id: int) -> dict[str, Any]:
    evento = session.get(Actividad, evento_id)
    if evento is None or evento.tipo != "EVENTO_RECAUDACION":
        raise NoEncontradoError("No existe el evento")
    gastos = [
        {"id": g.id, "fecha": g.fecha, "descripcion": g.descripcion, "proveedor": g.proveedor,
         "monto": dinero(a.monto), "comprobacion": g.comprobacion, "anulado": g.anulado_en is not None}
        for a, g in session.execute(
            select(AsignacionGasto, Gasto)
            .join(Gasto, Gasto.id == AsignacionGasto.gasto_id)
            .where(AsignacionGasto.actividad_id == evento.id)
            .order_by(Gasto.fecha)
        )
    ]  # fmt: skip
    ventas = [
        {"id": i.id, "fecha": i.fecha, "descripcion": i.descripcion, "monto": dinero(i.monto),
         "anulado": i.anulado_en is not None}
        for i in session.scalars(
            select(Ingreso).where(Ingreso.actividad_id == evento.id).order_by(Ingreso.fecha)
        )
    ]  # fmt: skip
    return {**resumen_evento(session, evento), "gastos": gastos, "ventas_detalle": ventas}


def resumen_recaudacion(session: Session, periodo_id: int) -> dict[str, Any]:
    """Esperado contra recibido de rifas, y lo recibido en donativos, eventos y otros."""
    por_tipo: dict[str, Decimal] = defaultdict(lambda: CERO)
    for tipo, monto in session.execute(
        select(Ingreso.tipo, func.sum(Ingreso.monto))
        .where(Ingreso.periodo_id == periodo_id, Ingreso.anulado_en.is_(None))
        .group_by(Ingreso.tipo)
    ):
        por_tipo[tipo] = dinero(monto)
    insumos = session.scalar(
        select(func.coalesce(func.sum(AsignacionGasto.monto), 0))
        .join(Gasto, Gasto.id == AsignacionGasto.gasto_id)
        .join(Actividad, Actividad.id == AsignacionGasto.actividad_id)
        .where(
            Actividad.periodo_id == periodo_id,
            Actividad.tipo == "EVENTO_RECAUDACION",
            Gasto.anulado_en.is_(None),
        )
    )
    return {
        "rifas": por_tipo["RIFA"],
        "donativos": por_tipo["DONATIVO"],
        "ventas_eventos": por_tipo["VENTA_EVENTO"],
        "insumos_eventos": dinero(insumos),
        "resultado_eventos": dinero(por_tipo["VENTA_EVENTO"] - Decimal(insumos)),
        "otros": por_tipo["OTRO"],
    }


