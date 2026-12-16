"""Fondos, responsables, entregas, gastos, reembolsos y libro de caja (etapa 9).

Reglas (docs/presupuesto/decisiones.md):
- Un fondo es una asignación virtual. Su asignado = planeado + arrastre confirmado +
  asignaciones adicionales; su disponible = asignado − gastado − comprometido (reembolsos
  aprobados). Los sobrantes se quedan en el fondo; no hay transferencias automáticas.
- Entregar efectivo a un responsable **no es gasto**: solo cambia dónde está el dinero
  (caja central o custodia). El gasto se cuenta una vez, al registrarse.
- Coordinación ve y opera solo los fondos de los que es responsable vigente
  (`fondo_responsables`), no por su rol. Mesa ve y opera todo.
- Nada se borra: un gasto o una entrega se anulan con un reverso en el libro de caja.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.permisos import puede_administrar_finanzas
from app.auth.seguridad import Sesion
from app.models import (
    Actividad,
    AperturaCaja,
    AsignacionFondo,
    AsignacionGasto,
    Comprobante,
    Comunidad,
    Fondo,
    FondoPeriodo,
    FondoResponsable,
    Gasto,
    GastoOperativoConfig,
    Integrante,
    Microproyecto,
    MovimientoCaja,
    Periodo,
    Reembolso,
)
from app.services.auditoria import registrar_auditoria
from app.services.cobranza import (
    _motivo,
    _reverso,
    comprobante_libre,
    confirmar_reglas,
    exigir_fecha_pasada,
)
from app.services.errores import (
    ConflictoError,
    NoEncontradoError,
    ReglaDeNegocioError,
    ValidacionError,
)
from app.services.presupuesto import (
    _motivo_de_revision,
    ahora,
    es_base_demo,
    exigir_finanzas_abiertas,
    exigir_version,
    periodo_por_codigo,
    registrar_revision,
    tocar,
)
from app.services.proyeccion import CERO, dinero, presupuesto_de

CATEGORIAS_LIBRES = ("PRESUPUESTO_COMUNIDAD", "PRESUPUESTO_MP", "ADMINISTRATIVO", "INSUMOS_EVENTO")


# --- Alcance ------------------------------------------------------------------------


def es_finanzas(sesion: Sesion) -> bool:
    return puede_administrar_finanzas(sesion.rol)


def fondos_a_cargo(session: Session, integrante_id: int | None) -> set[int]:
    """Fondos (identidad permanente) de los que la persona es responsable vigente."""
    if integrante_id is None:
        return set()
    return set(
        session.scalars(
            select(FondoResponsable.fondo_id).where(
                FondoResponsable.integrante_id == integrante_id, FondoResponsable.hasta.is_(None)
            )
        )
    )


def exigir_fondo_visible(session: Session, sesion: Sesion, fondo_periodo_id: int) -> FondoPeriodo:
    """404 si no existe o si quien consulta no es Mesa ni responsable del fondo."""
    fondo_periodo = session.get(FondoPeriodo, fondo_periodo_id)
    if fondo_periodo is None or not (
        es_finanzas(sesion)
        or fondo_periodo.fondo_id in fondos_a_cargo(session, sesion.integrante_id)
    ):
        raise NoEncontradoError("No existe el fondo")
    return fondo_periodo


def puede_ver_comprobante(session: Session, sesion: Sesion, comprobante: Comprobante) -> bool:
    if es_finanzas(sesion) or comprobante.subido_por == sesion.usuario_id:
        return True
    if sesion.integrante_id is not None and comprobante.integrante_id == sesion.integrante_id:
        return True
    a_cargo = fondos_a_cargo(session, sesion.integrante_id)
    if not a_cargo:
        return False
    en_gasto = session.scalar(
        select(Gasto.id)
        .join(AsignacionGasto, AsignacionGasto.gasto_id == Gasto.id)
        .join(FondoPeriodo, FondoPeriodo.id == AsignacionGasto.fondo_periodo_id)
        .where(Gasto.comprobante_id == comprobante.id, FondoPeriodo.fondo_id.in_(a_cargo))
        .limit(1)
    )
    en_reembolso = session.scalar(
        select(Reembolso.id)
        .join(FondoPeriodo, FondoPeriodo.id == Reembolso.fondo_periodo_id)
        .where(Reembolso.comprobante_id == comprobante.id, FondoPeriodo.fondo_id.in_(a_cargo))
        .limit(1)
    )
    return en_gasto is not None or en_reembolso is not None


# --- Métricas -----------------------------------------------------------------------


def _signo():
    """Un reverso resta lo que su original sumó."""
    return case((MovimientoCaja.revierte_id.is_(None), MovimientoCaja.monto), else_=-MovimientoCaja.monto)


def custodia(session: Session, custodio_id: int, fondo_periodo_id: int | None = None) -> Decimal:
    """Efectivo que tiene una persona: entregas + ingresos − devoluciones − egresos."""
    efecto = case(
        (MovimientoCaja.tipo.in_(("ENTREGA", "INGRESO")), _signo()),
        else_=-_signo(),
    )
    consulta = select(func.coalesce(func.sum(efecto), 0)).where(
        MovimientoCaja.cuenta == "CUSTODIA", MovimientoCaja.custodio_id == custodio_id
    )
    if fondo_periodo_id is not None:
        consulta = consulta.where(MovimientoCaja.fondo_periodo_id == fondo_periodo_id)
    return dinero(session.scalar(consulta))


def _metricas(session: Session, ids: list[int]) -> dict[int, dict[str, Any]]:
    if not ids:
        return {}
    base = {
        fp.id: fp for fp in session.scalars(select(FondoPeriodo).where(FondoPeriodo.id.in_(ids)))
    }
    adicionales = dict(
        session.execute(
            select(AsignacionFondo.fondo_periodo_id, func.sum(AsignacionFondo.monto))
            .where(AsignacionFondo.fondo_periodo_id.in_(ids))
            .group_by(AsignacionFondo.fondo_periodo_id)
        ).all()
    )
    gastos = {
        fila.fondo_periodo_id: fila
        for fila in session.execute(
            select(
                AsignacionGasto.fondo_periodo_id,
                func.sum(AsignacionGasto.monto).label("gastado"),
                func.sum(
                    case((Gasto.comprobacion == "COMPROBADO", AsignacionGasto.monto), else_=0)
                ).label("comprobado"),
                func.count(func.distinct(case((Gasto.comprobacion == "PENDIENTE", Gasto.id)))).label(
                    "por_comprobar"
                ),
            )
            .join(Gasto, Gasto.id == AsignacionGasto.gasto_id)
            .where(AsignacionGasto.fondo_periodo_id.in_(ids), Gasto.anulado_en.is_(None))
            .group_by(AsignacionGasto.fondo_periodo_id)
        )
    }
    reembolsos = {
        fila.fondo_periodo_id: fila
        for fila in session.execute(
            select(
                Reembolso.fondo_periodo_id,
                func.sum(case((Reembolso.estado == "APROBADO", Reembolso.monto), else_=0)).label(
                    "comprometido"
                ),
                func.count().filter(Reembolso.estado == "PENDIENTE").label("pendientes"),
            )
            .where(Reembolso.fondo_periodo_id.in_(ids))
            .group_by(Reembolso.fondo_periodo_id)
        )
    }
    entregas = dict(
        session.execute(
            select(
                MovimientoCaja.fondo_periodo_id,
                func.sum(case((MovimientoCaja.tipo == "ENTREGA", _signo()), else_=-_signo())),
            )
            .where(
                MovimientoCaja.fondo_periodo_id.in_(ids),
                MovimientoCaja.tipo.in_(("ENTREGA", "DEVOLUCION")),
            )
            .group_by(MovimientoCaja.fondo_periodo_id)
        ).all()
    )
    en_custodia = dict(
        session.execute(
            select(
                MovimientoCaja.fondo_periodo_id,
                func.sum(
                    case(
                        (MovimientoCaja.tipo.in_(("ENTREGA", "INGRESO")), _signo()),
                        else_=-_signo(),
                    )
                ),
            )
            .where(MovimientoCaja.fondo_periodo_id.in_(ids), MovimientoCaja.cuenta == "CUSTODIA")
            .group_by(MovimientoCaja.fondo_periodo_id)
        ).all()
    )
    resultado = {}
    for fondo_periodo_id, fp in base.items():
        asignado = dinero(
            fp.asignacion_nueva + (fp.arrastre_confirmado or 0) + (adicionales.get(fp.id) or 0)
        )
        g = gastos.get(fp.id)
        r = reembolsos.get(fp.id)
        gastado = dinero(g.gastado if g else 0)
        comprometido = dinero(r.comprometido if r else 0)
        usado = gastado + comprometido
        resultado[fondo_periodo_id] = {
            "planeado": dinero(fp.asignacion_nueva),
            "arrastre_confirmado": (
                dinero(fp.arrastre_confirmado) if fp.arrastre_confirmado is not None else None
            ),
            "asignaciones_adicionales": dinero(adicionales.get(fp.id)),
            "asignado": asignado,
            "entregado": dinero(entregas.get(fp.id)),
            "en_custodia": dinero(en_custodia.get(fp.id)),
            "gastado": gastado,
            "comprobado": dinero(g.comprobado if g else 0),
            "gastos_por_comprobar": int(g.por_comprobar) if g else 0,
            "comprometido": comprometido,
            "reembolsos_pendientes": int(r.pendientes) if r else 0,
            "disponible": dinero(asignado - usado),
            "porcentaje_usado": (
                dinero(usado * 100 / asignado) if asignado > 0 else None
            ),
        }
    return resultado


def metricas_fondo(session: Session, fondo_periodo_id: int) -> dict[str, Any]:
    metricas = _metricas(session, [fondo_periodo_id])
    if fondo_periodo_id not in metricas:
        raise NoEncontradoError("No existe el fondo del semestre")
    return metricas[fondo_periodo_id]


def _responsables(session: Session, fondo_ids: list[int], *, historial: bool = False) -> dict[int, list]:
    consulta = (
        select(FondoResponsable, Integrante.nombre)
        .join(Integrante, Integrante.id == FondoResponsable.integrante_id)
        .where(FondoResponsable.fondo_id.in_(fondo_ids))
        .order_by(FondoResponsable.desde)
    )
    if not historial:
        consulta = consulta.where(FondoResponsable.hasta.is_(None))
    resultado: dict[int, list] = defaultdict(list)
    for r, nombre in session.execute(consulta):
        resultado[r.fondo_id].append(
            {"id": r.id, "integrante_id": r.integrante_id, "nombre": nombre, "desde": r.desde,
             "hasta": r.hasta, "motivo_retiro": r.motivo_retiro}
        )  # fmt: skip
    return resultado


def listar_fondos(
    session: Session, codigo: str, *, fondo_ids: set[int] | None = None
) -> list[dict[str, Any]]:
    """Fondos del semestre con sus cifras. `fondo_ids` limita a los de una persona."""
    periodo = periodo_por_codigo(session, codigo)
    consulta = (
        select(FondoPeriodo, Fondo, Comunidad.nombre, Microproyecto.codigo)
        .join(Fondo, Fondo.id == FondoPeriodo.fondo_id)
        .join(Comunidad, Comunidad.id == Fondo.comunidad_id)
        .outerjoin(Microproyecto, Microproyecto.id == Fondo.microproyecto_id)
        .where(FondoPeriodo.periodo_id == periodo.id)
        .order_by(Comunidad.nombre, Microproyecto.codigo.asc().nulls_first())
    )
    if fondo_ids is not None:
        consulta = consulta.where(Fondo.id.in_(fondo_ids or {-1}))
    filas = session.execute(consulta).all()
    metricas = _metricas(session, [fp.id for fp, *_ in filas])
    responsables = _responsables(session, [f.id for _, f, *_ in filas])
    return [
        {
            "fondo_periodo_id": fp.id, "fondo_id": fondo.id, "periodo": codigo,
            "tipo": fondo.tipo, "comunidad_id": fondo.comunidad_id, "comunidad": comunidad,
            "microproyecto": mp, "nombre": f"{comunidad} · {mp or 'General'}",
            "estado": fp.estado, "version": fp.version,
            "responsables": responsables.get(fondo.id, []),
            "pendiente_de_asignacion": not responsables.get(fondo.id),
            **metricas[fp.id],
        }  # fmt: skip
        for fp, fondo, comunidad, mp in filas
    ]


def detalle_fondo(session: Session, fondo_periodo_id: int) -> dict[str, Any]:
    fp = session.get(FondoPeriodo, fondo_periodo_id)
    if fp is None:
        raise NoEncontradoError("No existe el fondo")
    codigo = session.scalar(select(Periodo.codigo).where(Periodo.id == fp.periodo_id))
    resumen = next(
        f for f in listar_fondos(session, codigo, fondo_ids={fp.fondo_id})
        if f["fondo_periodo_id"] == fp.id
    )
    nombres = dict(session.execute(select(Integrante.id, Integrante.nombre)).all())
    gastos = [
        {"id": g.id, "categoria": g.categoria, "fecha": g.fecha, "descripcion": g.descripcion,
         "proveedor": g.proveedor, "monto": dinero(g.monto), "monto_fondo": dinero(a.monto),
         "comprobacion": g.comprobacion, "comprobante_id": g.comprobante_id,
         "anulado": g.anulado_en is not None, "motivo_anulacion": g.motivo_anulacion,
         "cuenta": cuenta, "custodio": nombres.get(custodio), "version": g.version,
         "creado_en": g.creado_en}
        for a, g, cuenta, custodio in session.execute(
            select(AsignacionGasto, Gasto, MovimientoCaja.cuenta, MovimientoCaja.custodio_id)
            .join(Gasto, Gasto.id == AsignacionGasto.gasto_id)
            .outerjoin(MovimientoCaja, (MovimientoCaja.gasto_id == Gasto.id)
                       & MovimientoCaja.revierte_id.is_(None))
            .where(AsignacionGasto.fondo_periodo_id == fp.id)
            .order_by(Gasto.fecha.desc(), Gasto.id.desc())
        )
    ]  # fmt: skip
    revertidos = set(
        session.scalars(select(MovimientoCaja.revierte_id).where(MovimientoCaja.revierte_id.is_not(None)))
    )
    entregas = [
        {"id": m.id, "tipo": m.tipo, "fecha": m.fecha, "monto": dinero(m.monto),
         "custodio_id": m.custodio_id, "custodio": nombres.get(m.custodio_id),
         "referencia": m.referencia, "nota": m.nota, "es_reverso": m.revierte_id is not None,
         "revertido": m.id in revertidos}
        for m in session.scalars(
            select(MovimientoCaja)
            .where(MovimientoCaja.fondo_periodo_id == fp.id,
                   MovimientoCaja.tipo.in_(("ENTREGA", "DEVOLUCION")))
            .order_by(MovimientoCaja.fecha.desc(), MovimientoCaja.id.desc())
        )
    ]  # fmt: skip
    adicionales = [
        {"id": a.id, "origen": a.origen, "monto": dinero(a.monto), "motivo": a.motivo,
         "ingreso_id": a.ingreso_id, "creado_en": a.creado_en}
        for a in session.scalars(
            select(AsignacionFondo).where(AsignacionFondo.fondo_periodo_id == fp.id)
            .order_by(AsignacionFondo.creado_en)
        )
    ]  # fmt: skip
    return {
        **resumen,
        "responsables_historial": _responsables(session, [fp.fondo_id], historial=True).get(
            fp.fondo_id, []
        ),
        "custodias": [
            {"integrante_id": r["integrante_id"], "nombre": r["nombre"],
             "efectivo": custodia(session, r["integrante_id"], fp.id)}
            for r in resumen["responsables"]
        ],  # fmt: skip
        "gastos": gastos,
        "entregas": entregas,
        "reembolsos": listar_reembolsos(session, fondo_periodo_ids=[fp.id]),
        "asignaciones": adicionales,
    }


# --- Planeación de fondos -----------------------------------------------------------


def actualizar_fondo(
    session: Session,
    fondo_periodo_id: int,
    *,
    version: int,
    usuario_id: int,
    asignacion_nueva: Decimal | None = None,
    arrastre_confirmado: Decimal | None = None,
    motivo: str | None = None,
) -> dict[str, Any]:
    """Cambia lo planeado o confirma el sobrante del semestre anterior. Con el
    presupuesto aprobado es una revisión extraordinaria (motivo y línea base nueva)."""
    fp = session.scalar(
        select(FondoPeriodo).where(FondoPeriodo.id == fondo_periodo_id).with_for_update()
    )
    if fp is None:
        raise NoEncontradoError("No existe el fondo")
    exigir_version(fp, version)
    presupuesto = presupuesto_de(session, fp.periodo_id)
    exigir_finanzas_abiertas(presupuesto)
    antes = {"asignacion_nueva": str(fp.asignacion_nueva),
             "arrastre_confirmado": str(fp.arrastre_confirmado)}  # fmt: skip
    cambia_plan = asignacion_nueva is not None and dinero(asignacion_nueva) != fp.asignacion_nueva
    motivo = _motivo_de_revision(presupuesto, motivo) if cambia_plan else (motivo or None)
    if asignacion_nueva is not None:
        if asignacion_nueva < 0:
            raise ReglaDeNegocioError("La asignación no puede ser negativa")
        fp.asignacion_nueva = dinero(asignacion_nueva)
    if arrastre_confirmado is not None:
        fp.arrastre_confirmado = dinero(arrastre_confirmado)
        fp.arrastre_confirmado_por = usuario_id
    tocar(fp, usuario_id)
    session.flush()
    metricas = metricas_fondo(session, fp.id)
    if metricas["disponible"] < 0:
        raise ReglaDeNegocioError("Con ese cambio el fondo quedaría con disponible negativo")
    despues = {"asignacion_nueva": str(fp.asignacion_nueva),
               "arrastre_confirmado": str(fp.arrastre_confirmado)}  # fmt: skip
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="ACTUALIZAR_FONDO", entidad="fondos_periodo",
        entidad_id=fp.id, antes=antes, despues=despues,
    )  # fmt: skip
    revision = None
    if cambia_plan and presupuesto.estado == "APROBADO":
        revision = registrar_revision(
            session, presupuesto, tipo="REVISION", motivo=motivo,
            cambios={"fondo_periodo_id": fp.id, "antes": antes, "despues": despues},
            usuario_id=usuario_id,
        )  # fmt: skip
    return {"metricas": metricas, "revision": revision}


# --- Responsables -------------------------------------------------------------------


def asignar_responsable(
    session: Session, fondo_id: int, integrante_id: int, *, usuario_id: int
) -> FondoResponsable:
    fondo = session.get(Fondo, fondo_id)
    if fondo is None:
        raise NoEncontradoError("No existe el fondo")
    persona = session.get(Integrante, integrante_id)
    if persona is None:
        raise NoEncontradoError("No existe la persona")
    if not persona.activo:
        raise ReglaDeNegocioError("Una persona inactiva no puede ser responsable")
    if integrante_id in {
        r.integrante_id
        for r in session.scalars(
            select(FondoResponsable).where(
                FondoResponsable.fondo_id == fondo_id, FondoResponsable.hasta.is_(None)
            )
        )
    }:
        raise ConflictoError("Ya es responsable de ese fondo")
    responsable = FondoResponsable(
        fondo_id=fondo_id, integrante_id=integrante_id, asignado_por=usuario_id
    )
    session.add(responsable)
    try:
        session.flush()
    except IntegrityError:
        raise ConflictoError("Ya es responsable de ese fondo") from None
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="ASIGNAR_RESPONSABLE", entidad="fondo_responsables",
        entidad_id=responsable.id, despues={"fondo_id": fondo_id, "integrante_id": integrante_id},
    )  # fmt: skip
    return responsable


def retirar_responsable(
    session: Session, responsable_id: int, *, motivo: str, usuario_id: int
) -> FondoResponsable:
    responsable = session.scalar(
        select(FondoResponsable).where(FondoResponsable.id == responsable_id).with_for_update()
    )
    if responsable is None or responsable.hasta is not None:
        raise NoEncontradoError("No existe esa asignación vigente")
    en_mano = custodia(session, responsable.integrante_id)
    fondos_periodo = session.scalars(
        select(FondoPeriodo.id).where(FondoPeriodo.fondo_id == responsable.fondo_id)
    ).all()
    if any(custodia(session, responsable.integrante_id, fp) > 0 for fp in fondos_periodo):
        raise ReglaDeNegocioError(
            "Tiene efectivo del fondo en custodia; registra primero la devolución"
        )
    momento = ahora()
    session.execute(
        update(FondoResponsable)
        .where(FondoResponsable.id == responsable.id)
        .values(hasta=momento, retirado_por=usuario_id, motivo_retiro=_motivo(motivo))
    )
    session.flush()
    session.refresh(responsable)
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="RETIRAR_RESPONSABLE", entidad="fondo_responsables",
        entidad_id=responsable.id, despues={"motivo": responsable.motivo_retiro,
                                            "custodia_total": str(en_mano)},
    )  # fmt: skip
    return responsable


# --- Entregas y devoluciones --------------------------------------------------------


def _responsable_vigente(session: Session, fondo_id: int, integrante_id: int) -> None:
    if integrante_id not in {
        r for r in session.scalars(
            select(FondoResponsable.integrante_id).where(
                FondoResponsable.fondo_id == fondo_id, FondoResponsable.hasta.is_(None)
            )
        )
    }:
        raise ReglaDeNegocioError("La persona no es responsable vigente de ese fondo")


def mover_custodia(
    session: Session,
    *,
    tipo: str,
    fondo_periodo_id: int,
    custodio_id: int,
    monto: Decimal,
    fecha: date,
    referencia: str | None,
    nota: str | None,
    usuario_id: int,
) -> MovimientoCaja:
    """ENTREGA: de la caja central a la custodia de un responsable. DEVOLUCION: de regreso.
    Ninguna cambia el disponible del fondo."""
    if tipo not in ("ENTREGA", "DEVOLUCION"):
        raise ReglaDeNegocioError("Tipo no válido")
    fp = session.get(FondoPeriodo, fondo_periodo_id)
    if fp is None:
        raise NoEncontradoError("No existe el fondo")
    exigir_finanzas_abiertas(presupuesto_de(session, fp.periodo_id))
    monto = dinero(monto)
    if monto <= 0:
        raise ReglaDeNegocioError("El monto debe ser mayor que 0")
    exigir_fecha_pasada(fecha)
    en_mano = custodia(session, custodio_id, fp.id)
    if tipo == "ENTREGA":
        _responsable_vigente(session, fp.fondo_id, custodio_id)
        metricas = metricas_fondo(session, fp.id)
        if en_mano + monto > metricas["disponible"]:
            raise ReglaDeNegocioError(
                f"Con esta entrega habría {en_mano + monto} en custodia y el fondo solo tiene "
                f"{metricas['disponible']} disponible"
            )
    elif monto > en_mano:
        raise ReglaDeNegocioError(f"Solo tiene {en_mano} de este fondo en custodia")
    movimiento = MovimientoCaja(
        fecha=fecha, periodo_id=fp.periodo_id, tipo=tipo, monto=monto, cuenta="CUSTODIA",
        custodio_id=custodio_id, fondo_periodo_id=fp.id, referencia=referencia, nota=nota,
        creado_por=usuario_id, simulado=es_base_demo(session),
    )  # fmt: skip
    session.add(movimiento)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion=f"REGISTRAR_{tipo}", entidad="movimientos_caja",
        entidad_id=movimiento.id,
        despues={"fondo_periodo_id": fp.id, "custodio_id": custodio_id, "monto": str(monto)},
    )  # fmt: skip
    return movimiento


def revertir_movimiento(
    session: Session, movimiento_id: int, *, motivo: str, usuario_id: int
) -> MovimientoCaja:
    """Solo entregas y devoluciones; los pagos, ingresos y gastos se anulan en su registro."""
    original = session.get(MovimientoCaja, movimiento_id)
    if original is None:
        raise NoEncontradoError("No existe el movimiento")
    if original.tipo not in ("ENTREGA", "DEVOLUCION") or original.revierte_id is not None:
        raise ReglaDeNegocioError("Este movimiento se corrige anulando su pago, ingreso o gasto")
    if session.scalar(select(MovimientoCaja.id).where(MovimientoCaja.revierte_id == original.id)):
        raise ConflictoError("El movimiento ya estaba revertido")
    if original.periodo_id is not None:
        exigir_finanzas_abiertas(presupuesto_de(session, original.periodo_id))
    if original.tipo == "ENTREGA" and custodia(
        session, original.custodio_id, original.fondo_periodo_id
    ) < original.monto:
        raise ReglaDeNegocioError("Esa entrega ya se gastó o devolvió en parte; no se revierte")
    reverso = _reverso(original, usuario_id, _motivo(motivo))
    session.add(reverso)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="REVERTIR_MOVIMIENTO", entidad="movimientos_caja",
        entidad_id=original.id, despues={"reverso_id": reverso.id, "motivo": motivo},
    )  # fmt: skip
    return reverso


# --- Gastos -------------------------------------------------------------------------


@dataclass
class Destino:
    monto: Decimal
    fondo_periodo_id: int | None = None
    actividad_id: int | None = None
    gasto_operativo_id: int | None = None


def _validar_destinos(
    session: Session, periodo_id: int, categoria: str, destinos: list[Destino]
) -> list[dict]:
    errores = []
    for indice, d in enumerate(destinos):
        donde = f"asignaciones[{indice}]"
        if sum(x is not None for x in (d.fondo_periodo_id, d.actividad_id, d.gasto_operativo_id)) != 1:
            errores.append({"campo": donde, "detalle": "Indica un solo destino"})
            continue
        if d.monto <= 0:
            errores.append({"campo": donde, "detalle": "El monto debe ser mayor que 0"})
        if d.fondo_periodo_id is not None:
            fila = session.execute(
                select(FondoPeriodo, Fondo.tipo)
                .join(Fondo, Fondo.id == FondoPeriodo.fondo_id)
                .where(FondoPeriodo.id == d.fondo_periodo_id)
            ).one_or_none()
            if fila is None or fila[0].periodo_id != periodo_id:
                errores.append({"campo": donde, "detalle": "El fondo no es de este semestre"})
                continue
            esperada = "PRESUPUESTO_COMUNIDAD" if fila[1] == "GENERAL" else "PRESUPUESTO_MP"
            if categoria not in (esperada, "ADMINISTRATIVO"):
                errores.append({"campo": donde, "detalle": f"Un gasto de este fondo es {esperada}"})
            elif metricas_fondo(session, d.fondo_periodo_id)["disponible"] < d.monto:
                errores.append({"campo": donde, "detalle": "El fondo no tiene disponible suficiente"})
        elif d.actividad_id is not None:
            actividad = session.get(Actividad, d.actividad_id)
            if actividad is None or actividad.periodo_id != periodo_id:
                errores.append({"campo": donde, "detalle": "La actividad no es de este semestre"})
            elif actividad.tipo != "EVENTO_RECAUDACION" or categoria != "INSUMOS_EVENTO":
                errores.append({"campo": donde,
                                "detalle": "A una actividad solo se cargan insumos de un evento"})
        else:
            operativo = session.get(GastoOperativoConfig, d.gasto_operativo_id)
            if operativo is None or operativo.periodo_id != periodo_id:
                errores.append({"campo": donde, "detalle": "El gasto operativo no es del semestre"})
            elif categoria != "ADMINISTRATIVO":
                errores.append({"campo": donde, "detalle": "Un gasto operativo es ADMINISTRATIVO"})
    return errores


def registrar_gasto(
    session: Session,
    codigo: str,
    *,
    categoria: str,
    monto: Decimal,
    fecha: date,
    descripcion: str,
    proveedor: str | None,
    destinos: list[Destino],
    usuario_id: int,
    cuenta: str = "CENTRAL",
    custodio_id: int | None = None,
    comprobante_id: int | None = None,
    comprobante_de: int | None = None,
    referencia: str | None = None,
) -> Gasto:
    """Un gasto, sus asignaciones (que suman el importe) y su egreso de la caja central o de
    la custodia de un responsable. El transporte y los reembolsos tienen su propio flujo."""
    periodo = periodo_por_codigo(session, codigo)
    exigir_finanzas_abiertas(presupuesto_de(session, periodo.id))
    if categoria not in CATEGORIAS_LIBRES:
        raise ReglaDeNegocioError("Categoría no válida (transporte y reembolsos tienen su flujo)")
    monto = dinero(monto)
    if monto <= 0:
        raise ReglaDeNegocioError("El monto debe ser mayor que 0")
    exigir_fecha_pasada(fecha, "La fecha del gasto")
    if not descripcion.strip():
        raise ReglaDeNegocioError("Describe el gasto")
    errores = _validar_destinos(session, periodo.id, categoria, destinos)
    if not destinos:
        errores.append({"campo": "asignaciones", "detalle": "Indica a qué se carga el gasto"})
    elif dinero(sum((d.monto for d in destinos), CERO)) != monto:
        errores.append({"campo": "asignaciones", "detalle": "Las asignaciones no suman el importe"})
    fondo_custodia = None
    if cuenta == "CUSTODIA":
        fondos = {d.fondo_periodo_id for d in destinos}
        if custodio_id is None or len(fondos) != 1 or None in fondos:
            errores.append({"campo": "cuenta",
                            "detalle": "Un gasto desde custodia es de un solo fondo y una persona"})
        else:
            fondo_custodia = fondos.pop()
            if custodia(session, custodio_id, fondo_custodia) < monto:
                errores.append({"campo": "monto", "detalle": "No tiene suficiente efectivo del fondo en custodia"})
    elif cuenta != "CENTRAL" or custodio_id is not None:
        errores.append({"campo": "cuenta", "detalle": "Cuenta no válida"})
    if errores:
        raise ValidacionError("No se registró el gasto", errores)
    if comprobante_id is not None:
        comprobante_libre(session, comprobante_id, usuario_id=comprobante_de)

    simulado = es_base_demo(session)
    gasto = Gasto(
        categoria=categoria, monto=monto, fecha=fecha, periodo_id=periodo.id,
        descripcion=descripcion.strip(), proveedor=(proveedor or "").strip() or None,
        comprobante_id=comprobante_id, creado_por=usuario_id, actualizado_por=usuario_id,
        simulado=simulado,
    )  # fmt: skip
    session.add(gasto)
    session.flush()
    session.add_all(
        AsignacionGasto(
            gasto_id=gasto.id, monto=dinero(d.monto), fondo_periodo_id=d.fondo_periodo_id,
            actividad_id=d.actividad_id, gasto_operativo_id=d.gasto_operativo_id,
        )  # fmt: skip
        for d in destinos
    )
    session.add(
        MovimientoCaja(
            fecha=fecha, periodo_id=periodo.id, tipo="EGRESO", monto=monto, cuenta=cuenta,
            custodio_id=custodio_id, fondo_periodo_id=fondo_custodia, gasto_id=gasto.id,
            referencia=referencia, comprobante_id=None, nota=descripcion.strip()[:500],
            creado_por=usuario_id, simulado=simulado,
        )  # fmt: skip
    )
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="REGISTRAR_GASTO", entidad="gastos",
        entidad_id=gasto.id,
        despues={"categoria": categoria, "monto": str(monto), "cuenta": cuenta,
                 "custodio_id": custodio_id, "asignaciones": len(destinos)},
    )  # fmt: skip
    confirmar_reglas(session)
    return gasto


def _gasto(session: Session, gasto_id: int) -> Gasto:
    gasto = session.scalar(select(Gasto).where(Gasto.id == gasto_id).with_for_update())
    if gasto is None:
        raise NoEncontradoError("No existe el gasto")
    return gasto


def fondos_del_gasto(session: Session, gasto_id: int) -> set[int]:
    return set(
        session.scalars(
            select(FondoPeriodo.fondo_id)
            .join(AsignacionGasto, AsignacionGasto.fondo_periodo_id == FondoPeriodo.id)
            .where(AsignacionGasto.gasto_id == gasto_id)
        )
    )


def adjuntar_comprobante(
    session: Session, sesion: Sesion, gasto_id: int, *, version: int, comprobante_id: int
) -> Gasto:
    """La factura o ticket de un gasto. Lo sube Mesa o un responsable del fondo; Mesa lo
    revisa después y lo marca como comprobado."""
    gasto = _gasto(session, gasto_id)
    if not es_finanzas(sesion) and not (
        fondos_del_gasto(session, gasto.id) & fondos_a_cargo(session, sesion.integrante_id)
    ):
        raise NoEncontradoError("No existe el gasto")
    exigir_version(gasto, version)
    if gasto.anulado_en is not None:
        raise ReglaDeNegocioError("El gasto está anulado")
    if gasto.comprobacion == "COMPROBADO":
        raise ReglaDeNegocioError("El gasto ya está comprobado")
    comprobante_libre(session, comprobante_id, usuario_id=sesion.usuario_id)
    gasto.comprobante_id = comprobante_id
    tocar(gasto, sesion.usuario_id)
    session.flush()
    registrar_auditoria(
        session, usuario_id=sesion.usuario_id, accion="ADJUNTAR_COMPROBANTE_GASTO",
        entidad="gastos", entidad_id=gasto.id, despues={"comprobante_id": comprobante_id},
    )  # fmt: skip
    return gasto


def comprobar_gasto(session: Session, gasto_id: int, *, version: int, usuario_id: int) -> Gasto:
    gasto = _gasto(session, gasto_id)
    exigir_version(gasto, version)
    if gasto.anulado_en is not None:
        raise ReglaDeNegocioError("El gasto está anulado")
    if gasto.comprobacion == "COMPROBADO":
        raise ConflictoError("El gasto ya estaba comprobado")
    if gasto.comprobante_id is None:
        raise ReglaDeNegocioError("Falta el comprobante del gasto")
    momento = ahora()
    gasto.comprobacion, gasto.comprobado_por, gasto.comprobado_en = "COMPROBADO", usuario_id, momento
    tocar(gasto, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="COMPROBAR_GASTO", entidad="gastos",
        entidad_id=gasto.id,
    )  # fmt: skip
    return gasto


def anular_gasto(session: Session, gasto_id: int, *, version: int, motivo: str, usuario_id: int) -> Gasto:
    gasto = _gasto(session, gasto_id)
    exigir_version(gasto, version)
    if gasto.anulado_en is not None:
        raise ConflictoError("El gasto ya estaba anulado")
    if gasto.periodo_id is not None:
        exigir_finanzas_abiertas(presupuesto_de(session, gasto.periodo_id))
    if session.scalar(select(Reembolso.id).where(Reembolso.gasto_id == gasto.id)):
        raise ReglaDeNegocioError("Es el pago de un reembolso; no se anula desde aquí")
    motivo = _motivo(motivo)
    momento = ahora()
    gasto.anulado_en, gasto.anulado_por, gasto.motivo_anulacion = momento, usuario_id, motivo
    tocar(gasto, usuario_id, momento)
    original = session.scalar(
        select(MovimientoCaja).where(
            MovimientoCaja.gasto_id == gasto.id, MovimientoCaja.revierte_id.is_(None)
        )
    )
    if original is not None:
        session.add(_reverso(original, usuario_id, motivo))
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="ANULAR_GASTO", entidad="gastos",
        entidad_id=gasto.id, despues={"motivo": motivo},
    )  # fmt: skip
    confirmar_reglas(session)
    return gasto


def listar_gastos(
    session: Session,
    codigo: str,
    *,
    categoria: str | None = None,
    comprobacion: str | None = None,
    fondo_ids: set[int] | None = None,
) -> list[dict[str, Any]]:
    periodo = periodo_por_codigo(session, codigo)
    consulta = select(Gasto).where(Gasto.periodo_id == periodo.id)
    if categoria:
        consulta = consulta.where(Gasto.categoria == categoria)
    if comprobacion:
        consulta = consulta.where(Gasto.comprobacion == comprobacion, Gasto.anulado_en.is_(None))
    if fondo_ids is not None:
        consulta = consulta.where(
            Gasto.id.in_(
                select(AsignacionGasto.gasto_id)
                .join(FondoPeriodo, FondoPeriodo.id == AsignacionGasto.fondo_periodo_id)
                .where(FondoPeriodo.fondo_id.in_(fondo_ids or {-1}))
            )
        )
    gastos = list(session.scalars(consulta.order_by(Gasto.fecha.desc(), Gasto.id.desc())))
    ids = [g.id for g in gastos]
    destinos: dict[int, list[str]] = defaultdict(list)
    for gasto_id, comunidad, mp, actividad, operativo, salida in session.execute(
        select(
            AsignacionGasto.gasto_id, Comunidad.nombre, Microproyecto.codigo, Actividad.nombre,
            GastoOperativoConfig.concepto, AsignacionGasto.salida_brigada_id,
        )
        .outerjoin(FondoPeriodo, FondoPeriodo.id == AsignacionGasto.fondo_periodo_id)
        .outerjoin(Fondo, Fondo.id == FondoPeriodo.fondo_id)
        .outerjoin(Comunidad, Comunidad.id == Fondo.comunidad_id)
        .outerjoin(Microproyecto, Microproyecto.id == Fondo.microproyecto_id)
        .outerjoin(Actividad, Actividad.id == AsignacionGasto.actividad_id)
        .outerjoin(GastoOperativoConfig, GastoOperativoConfig.id == AsignacionGasto.gasto_operativo_id)
        .where(AsignacionGasto.gasto_id.in_(ids))
    ):  # fmt: skip
        if comunidad:
            destinos[gasto_id].append(f"{comunidad} · {mp or 'General'}")
        elif actividad:
            destinos[gasto_id].append(actividad)
        elif operativo:
            destinos[gasto_id].append(operativo)
        elif salida:
            destinos[gasto_id].append("Transporte")
    cuentas = {
        m.gasto_id: m
        for m in session.scalars(
            select(MovimientoCaja).where(
                MovimientoCaja.gasto_id.in_(ids), MovimientoCaja.revierte_id.is_(None)
            )
        )
    }
    nombres = dict(session.execute(select(Integrante.id, Integrante.nombre)).all())
    return [
        {"id": g.id, "categoria": g.categoria, "fecha": g.fecha, "descripcion": g.descripcion,
         "proveedor": g.proveedor, "monto": dinero(g.monto), "comprobacion": g.comprobacion,
         "comprobante_id": g.comprobante_id, "anulado": g.anulado_en is not None,
         "motivo_anulacion": g.motivo_anulacion, "destinos": sorted(set(destinos[g.id])),
         "cuenta": cuentas[g.id].cuenta if g.id in cuentas else None,
         "custodio": nombres.get(cuentas[g.id].custodio_id) if g.id in cuentas else None,
         "version": g.version, "creado_en": g.creado_en, "simulado": g.simulado}
        for g in gastos
    ]  # fmt: skip


# --- Reembolsos ---------------------------------------------------------------------


def fondos_para_reembolso(session: Session, sesion: Sesion, codigo: str) -> list[dict[str, Any]]:
    """A qué fondos puede pedir reembolso una persona: los de su comunidad (el general y el
    de su microproyecto) y los que tiene a cargo."""
    periodo = periodo_por_codigo(session, codigo)
    a_cargo = fondos_a_cargo(session, sesion.integrante_id)
    condiciones = [Fondo.id.in_(a_cargo or {-1})]
    if sesion.comunidad_id is not None:
        condiciones.append(
            (Fondo.comunidad_id == sesion.comunidad_id)
            & (Fondo.microproyecto_id.is_(None) | (Fondo.microproyecto_id == sesion.microproyecto_id))
        )
    return [
        {"fondo_periodo_id": fp.id, "nombre": f"{comunidad} · {mp or 'General'}"}
        for fp, comunidad, mp in session.execute(
            select(FondoPeriodo, Comunidad.nombre, Microproyecto.codigo)
            .join(Fondo, Fondo.id == FondoPeriodo.fondo_id)
            .join(Comunidad, Comunidad.id == Fondo.comunidad_id)
            .outerjoin(Microproyecto, Microproyecto.id == Fondo.microproyecto_id)
            .where(FondoPeriodo.periodo_id == periodo.id, or_(*condiciones))
            .order_by(Comunidad.nombre, Microproyecto.codigo.asc().nulls_first())
        )
    ]


def solicitar_reembolso(
    session: Session,
    sesion: Sesion,
    *,
    fondo_periodo_id: int,
    monto: Decimal,
    concepto: str,
    fecha_gasto: date,
    comprobante_id: int,
) -> Reembolso:
    if sesion.integrante_id is None:
        raise ReglaDeNegocioError("Tu cuenta no está ligada a una persona")
    fp = session.get(FondoPeriodo, fondo_periodo_id)
    if fp is None:
        raise NoEncontradoError("No existe el fondo")
    codigo = session.scalar(select(Periodo.codigo).where(Periodo.id == fp.periodo_id))
    if fp.id not in {f["fondo_periodo_id"] for f in fondos_para_reembolso(session, sesion, codigo)}:
        raise NoEncontradoError("No existe el fondo")
    exigir_finanzas_abiertas(presupuesto_de(session, fp.periodo_id))
    monto = dinero(monto)
    if monto <= 0:
        raise ReglaDeNegocioError("El monto debe ser mayor que 0")
    exigir_fecha_pasada(fecha_gasto, "La fecha del gasto")
    if not concepto.strip():
        raise ReglaDeNegocioError("Describe el gasto")
    comprobante_libre(session, comprobante_id, usuario_id=sesion.usuario_id)
    reembolso = Reembolso(
        solicitante_id=sesion.integrante_id, fondo_periodo_id=fp.id, monto=monto,
        concepto=concepto.strip(), fecha_gasto=fecha_gasto, comprobante_id=comprobante_id,
        creado_por=sesion.usuario_id, simulado=es_base_demo(session),
    )  # fmt: skip
    session.add(reembolso)
    session.flush()
    registrar_auditoria(
        session, usuario_id=sesion.usuario_id, accion="SOLICITAR_REEMBOLSO", entidad="reembolsos",
        entidad_id=reembolso.id, despues={"fondo_periodo_id": fp.id, "monto": str(monto)},
    )  # fmt: skip
    return reembolso


def _reembolso(session: Session, reembolso_id: int, version: int) -> Reembolso:
    reembolso = session.scalar(
        select(Reembolso).where(Reembolso.id == reembolso_id).with_for_update()
    )
    if reembolso is None:
        raise NoEncontradoError("No existe el reembolso")
    exigir_version(reembolso, version)
    exigir_finanzas_abiertas(
        presupuesto_de(session, session.get(FondoPeriodo, reembolso.fondo_periodo_id).periodo_id)
    )
    return reembolso


def aprobar_reembolso(session: Session, reembolso_id: int, *, version: int, usuario_id: int) -> Reembolso:
    """PENDIENTE → APROBADO: el monto queda comprometido en el fondo."""
    reembolso = _reembolso(session, reembolso_id, version)
    if reembolso.estado != "PENDIENTE":
        raise ConflictoError("El reembolso ya se revisó")
    if metricas_fondo(session, reembolso.fondo_periodo_id)["disponible"] < reembolso.monto:
        raise ReglaDeNegocioError("El fondo no tiene disponible suficiente para este reembolso")
    momento = ahora()
    reembolso.estado, reembolso.revisado_por, reembolso.revisado_en = "APROBADO", usuario_id, momento
    tocar(reembolso, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="APROBAR_REEMBOLSO", entidad="reembolsos",
        entidad_id=reembolso.id,
    )  # fmt: skip
    return reembolso


def rechazar_reembolso(
    session: Session, reembolso_id: int, *, version: int, motivo: str, usuario_id: int
) -> Reembolso:
    reembolso = _reembolso(session, reembolso_id, version)
    if reembolso.estado not in ("PENDIENTE", "APROBADO"):
        raise ConflictoError("El reembolso ya no se puede rechazar")
    momento = ahora()
    reembolso.estado, reembolso.motivo_rechazo = "RECHAZADO", _motivo(motivo)
    reembolso.revisado_por, reembolso.revisado_en = usuario_id, momento
    tocar(reembolso, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="RECHAZAR_REEMBOLSO", entidad="reembolsos",
        entidad_id=reembolso.id, despues={"motivo": reembolso.motivo_rechazo},
    )  # fmt: skip
    return reembolso


def pagar_reembolso(
    session: Session,
    reembolso_id: int,
    *,
    version: int,
    fecha: date,
    referencia: str | None,
    usuario_id: int,
) -> tuple[Reembolso, Gasto]:
    """APROBADO → PAGADO: un gasto REEMBOLSO del fondo, comprobado con la factura de la
    solicitud, y su egreso de la caja central."""
    reembolso = _reembolso(session, reembolso_id, version)
    if reembolso.estado != "APROBADO":
        raise ReglaDeNegocioError("Solo se paga un reembolso aprobado")
    exigir_fecha_pasada(fecha, "La fecha del pago")
    fp = session.get(FondoPeriodo, reembolso.fondo_periodo_id)
    simulado = es_base_demo(session)
    momento = ahora()
    gasto = Gasto(
        categoria="REEMBOLSO", monto=reembolso.monto, fecha=fecha, periodo_id=fp.periodo_id,
        descripcion=f"Reembolso {reembolso.id}: {reembolso.concepto}"[:500],
        comprobante_id=reembolso.comprobante_id, comprobacion="COMPROBADO",
        comprobado_por=usuario_id, comprobado_en=momento, creado_por=usuario_id,
        actualizado_por=usuario_id, simulado=simulado,
    )  # fmt: skip
    session.add(gasto)
    session.flush()
    session.add(AsignacionGasto(gasto_id=gasto.id, monto=reembolso.monto, fondo_periodo_id=fp.id))
    session.add(
        MovimientoCaja(
            fecha=fecha, periodo_id=fp.periodo_id, tipo="EGRESO", monto=reembolso.monto,
            cuenta="CENTRAL", gasto_id=gasto.id, referencia=referencia,
            nota=f"Reembolso {reembolso.id}", creado_por=usuario_id, simulado=simulado,
        )  # fmt: skip
    )
    reembolso.estado, reembolso.gasto_id = "PAGADO", gasto.id
    tocar(reembolso, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="PAGAR_REEMBOLSO", entidad="reembolsos",
        entidad_id=reembolso.id, despues={"gasto_id": gasto.id, "fecha": fecha.isoformat()},
    )  # fmt: skip
    confirmar_reglas(session)
    return reembolso, gasto


def listar_reembolsos(
    session: Session,
    *,
    estado: str | None = None,
    solicitante_id: int | None = None,
    fondo_periodo_ids: list[int] | None = None,
    fondo_ids: set[int] | None = None,
    periodo_id: int | None = None,
) -> list[dict[str, Any]]:
    consulta = (
        select(Reembolso, Integrante.nombre, Comunidad.nombre, Microproyecto.codigo)
        .join(Integrante, Integrante.id == Reembolso.solicitante_id)
        .join(FondoPeriodo, FondoPeriodo.id == Reembolso.fondo_periodo_id)
        .join(Fondo, Fondo.id == FondoPeriodo.fondo_id)
        .join(Comunidad, Comunidad.id == Fondo.comunidad_id)
        .outerjoin(Microproyecto, Microproyecto.id == Fondo.microproyecto_id)
        .order_by(Reembolso.creado_en.desc())
    )
    if estado:
        consulta = consulta.where(Reembolso.estado == estado)
    if solicitante_id is not None:
        consulta = consulta.where(Reembolso.solicitante_id == solicitante_id)
    if fondo_periodo_ids is not None:
        consulta = consulta.where(Reembolso.fondo_periodo_id.in_(fondo_periodo_ids))
    if fondo_ids is not None:
        consulta = consulta.where(Fondo.id.in_(fondo_ids or {-1}))
    if periodo_id is not None:
        consulta = consulta.where(FondoPeriodo.periodo_id == periodo_id)
    return [
        {"id": r.id, "solicitante_id": r.solicitante_id, "solicitante": nombre,
         "fondo_periodo_id": r.fondo_periodo_id, "fondo": f"{comunidad} · {mp or 'General'}",
         "monto": dinero(r.monto), "concepto": r.concepto, "fecha_gasto": r.fecha_gasto,
         "comprobante_id": r.comprobante_id, "estado": r.estado,
         "motivo_rechazo": r.motivo_rechazo, "gasto_id": r.gasto_id,
         "creado_en": r.creado_en, "revisado_en": r.revisado_en, "version": r.version,
         "simulado": r.simulado}
        for r, nombre, comunidad, mp in session.execute(consulta)
    ]  # fmt: skip


# --- Libro de caja ------------------------------------------------------------------


def libro_caja(
    session: Session,
    codigo: str,
    *,
    desde: date | None = None,
    hasta: date | None = None,
    tipo: str | None = None,
    cuenta: str | None = None,
) -> dict[str, Any]:
    """Movimientos del semestre con su efecto (+/−) en la caja central y en las
    custodias, y los saldos de cada una. Sin apertura confirmada, los saldos de la caja
    central son relativos (movimientos netos), no el efectivo real."""
    periodo = periodo_por_codigo(session, codigo)
    consulta = select(MovimientoCaja).where(MovimientoCaja.periodo_id == periodo.id)
    if desde:
        consulta = consulta.where(MovimientoCaja.fecha >= desde)
    if hasta:
        consulta = consulta.where(MovimientoCaja.fecha <= hasta)
    if tipo:
        consulta = consulta.where(MovimientoCaja.tipo == tipo)
    if cuenta:
        consulta = consulta.where(MovimientoCaja.cuenta == cuenta)
    movimientos = list(
        session.scalars(consulta.order_by(MovimientoCaja.fecha, MovimientoCaja.id))
    )
    nombres = dict(session.execute(select(Integrante.id, Integrante.nombre)).all())
    revertidos = set(
        session.scalars(select(MovimientoCaja.revierte_id).where(MovimientoCaja.revierte_id.is_not(None)))
    )
    filas = []
    for m in movimientos:
        signo = -1 if m.revierte_id is not None else 1
        # Efecto en la caja central y en la custodia de alguien.
        if m.tipo in ("ENTREGA", "DEVOLUCION"):
            central = (-m.monto if m.tipo == "ENTREGA" else m.monto) * signo
            custodia_ = -central
        elif m.cuenta == "CENTRAL":
            central = (m.monto if m.tipo == "INGRESO" else -m.monto) * signo
            custodia_ = CERO
        else:
            central = CERO
            custodia_ = (m.monto if m.tipo == "INGRESO" else -m.monto) * signo
        filas.append(
            {"id": m.id, "fecha": m.fecha, "tipo": m.tipo, "cuenta": m.cuenta,
             "monto": dinero(m.monto), "efecto_central": dinero(central),
             "efecto_custodia": dinero(custodia_), "custodio_id": m.custodio_id,
             "custodio": nombres.get(m.custodio_id), "fondo_periodo_id": m.fondo_periodo_id,
             "pago_id": m.pago_id, "ingreso_id": m.ingreso_id, "gasto_id": m.gasto_id,
             "revierte_id": m.revierte_id, "revertido": m.id in revertidos,
             "referencia": m.referencia, "nota": m.nota, "comprobante_id": m.comprobante_id,
             "creado_en": m.creado_en, "simulado": m.simulado}
        )  # fmt: skip
    custodias: dict[int, Decimal] = defaultdict(lambda: CERO)
    for f in filas:
        if f["custodio_id"] is not None:
            custodias[f["custodio_id"]] += f["efecto_custodia"]
    apertura = session.scalar(select(AperturaCaja).where(AperturaCaja.periodo_id == periodo.id))
    neto_central = dinero(sum((f["efecto_central"] for f in filas), CERO))
    return {
        "periodo": codigo,
        "apertura": (
            {"saldo_general_inicial": dinero(apertura.saldo_general_inicial),
             "saldo_central": dinero(apertura.saldo_central) if apertura.saldo_central is not None else None,
             "saldo_custodia": dinero(apertura.saldo_custodia) if apertura.saldo_custodia is not None else None,
             "referencia": apertura.referencia, "confirmado_en": apertura.confirmado_en}
            if apertura else None
        ),  # fmt: skip
        "filtrado": any(x is not None for x in (desde, hasta, tipo, cuenta)),
        "movimientos": filas,
        "totales": {
            "entradas": dinero(sum((f["efecto_central"] + f["efecto_custodia"] for f in filas
                                    if f["tipo"] == "INGRESO"), CERO)),
            "salidas": dinero(-sum((f["efecto_central"] + f["efecto_custodia"] for f in filas
                                    if f["tipo"] == "EGRESO"), CERO)),
            "neto_central": neto_central,
            "central": (
                dinero((apertura.saldo_central if apertura.saldo_central is not None
                        else apertura.saldo_general_inicial) + neto_central)
                if apertura else None
            ),
            "custodias": [
                {"integrante_id": i, "nombre": nombres.get(i), "efectivo": dinero(v)}
                for i, v in sorted(custodias.items(), key=lambda x: nombres.get(x[0]) or "")
                if v != 0
            ],
        },  # fmt: skip
    }


def confirmar_apertura(
    session: Session,
    codigo: str,
    *,
    saldo_general_inicial: Decimal,
    saldo_central: Decimal | None,
    saldo_custodia: Decimal | None,
    referencia: str,
    usuario_id: int,
) -> AperturaCaja:
    """Saldo inicial de caja que Mesa confirma (arqueo o estado de cuenta). Una sola vez."""
    periodo = periodo_por_codigo(session, codigo)
    exigir_finanzas_abiertas(presupuesto_de(session, periodo.id))
    if session.scalar(select(AperturaCaja.id).where(AperturaCaja.periodo_id == periodo.id)):
        raise ConflictoError("La apertura de caja ya está confirmada")
    if (saldo_central is None) != (saldo_custodia is None):
        raise ReglaDeNegocioError("Indica el desglose completo (central y custodia) o ninguno")
    if saldo_central is not None and dinero(saldo_central + saldo_custodia) != dinero(saldo_general_inicial):
        raise ReglaDeNegocioError("El desglose no suma el saldo inicial")
    if not referencia.strip():
        raise ReglaDeNegocioError("Indica de dónde sale el saldo (arqueo, estado de cuenta…)")
    apertura = AperturaCaja(
        periodo_id=periodo.id, saldo_general_inicial=dinero(saldo_general_inicial),
        saldo_central=saldo_central, saldo_custodia=saldo_custodia,
        referencia=referencia.strip(), confirmado_por=usuario_id,
    )  # fmt: skip
    session.add(apertura)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="CONFIRMAR_APERTURA_CAJA", entidad="aperturas_caja",
        entidad_id=apertura.id, despues={"saldo_general_inicial": str(apertura.saldo_general_inicial)},
    )  # fmt: skip
    return apertura
