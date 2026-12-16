"""Brigadas (actividades de tipo BRIGADA), sus salidas por comunidad y el pago semanal de
transporte.

- Una salida copia la tarifa vigente al programarse. Una tarifa nueva solo cambia las
  salidas PROGRAMADAS sin precio confirmado; confirmar el precio con el proveedor lo fija.
- Si una comunidad no llega al cupo mínimo, la salida no se cancela sola: Mesa la cancela
  o la realiza con una excepción y su motivo.
- Realizar una salida no crea puntos: se registran en Voluntariado con `actividad_id`.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, aliased

from app.models import (
    Actividad,
    AsignacionGasto,
    Comunidad,
    Gasto,
    IntegrantePeriodo,
    Integrante,
    LoteMovimientos,
    MovimientoCaja,
    MovimientoPuntos,
    Periodo,
    PlanTransporte,
    PresupuestoSemestral,
    SalidaBrigada,
    TarifaTransporte,
    TipoMovimiento,
)
from app.models.enums import EstadoPeriodo, TipoBrigada
from app.services.auditoria import registrar_auditoria
from app.services.errores import (
    ConflictoError,
    NoEncontradoError,
    ReglaDeNegocioError,
    ValidacionError,
)
from app.services.presupuesto import (
    Resultado,
    ahora,
    bloquear_presupuesto,
    exigir_finanzas_abiertas,
    exigir_version,
    tocar,
)
from app.services.proyeccion import CERO, a_json, dinero

# Día habitual de salida (lunes = 0). Las dobles salen en sábado y regresan en domingo.
SABADO, DOMINGO = 5, 6
DIA_HABITUAL = {"Huehuetlilla": SABADO, "Plomosas": SABADO, "Saucillo": DOMINGO}
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
TIPOS_PARTICIPACION = ("BRIGADA_SIMPLE", "BRIGADA_DOBLE")


@dataclass(frozen=True)
class DatosSalida:
    comunidad_id: int
    tipo_brigada: str
    plazas: int
    fecha_salida: date
    fecha_regreso: date


# --- Consultas ----------------------------------------------------------------------


def _pagadas(salida_ids: list[int] | None = None) -> Any:
    consulta = (
        select(AsignacionGasto.salida_brigada_id)
        .join(Gasto, Gasto.id == AsignacionGasto.gasto_id)
        .where(Gasto.anulado_en.is_(None), Gasto.categoria == "TRANSPORTE",
               AsignacionGasto.salida_brigada_id.isnot(None))
    )
    if salida_ids is not None:
        consulta = consulta.where(AsignacionGasto.salida_brigada_id.in_(salida_ids))
    return consulta


def personas_con_puntos(
    session: Session, actividad_id: int, tipos: tuple[str, ...] = TIPOS_PARTICIPACION
) -> dict[int, int]:
    """Personas con asistencia vigente (no revertida) registrada en los lotes ligados a la
    actividad, por comunidad."""
    reverso = aliased(MovimientoPuntos)
    filas = session.execute(
        select(Integrante.comunidad_id, func.count(func.distinct(Integrante.id)))
        .select_from(MovimientoPuntos)
        .join(LoteMovimientos, LoteMovimientos.id == MovimientoPuntos.lote_id)
        .join(TipoMovimiento, TipoMovimiento.id == MovimientoPuntos.tipo_id)
        .join(IntegrantePeriodo, IntegrantePeriodo.id == MovimientoPuntos.integrante_periodo_id)
        .join(Integrante, Integrante.id == IntegrantePeriodo.integrante_id)
        .where(
            LoteMovimientos.actividad_id == actividad_id,
            MovimientoPuntos.clase == "REGISTRO",
            TipoMovimiento.codigo.in_(tipos),
            ~exists().where(reverso.revierte_id == MovimientoPuntos.id),
        )
        .group_by(Integrante.comunidad_id)
    ).all()
    return dict(filas)


def detalle_brigada(session: Session, actividad: Actividad) -> dict[str, Any]:
    salidas = list(
        session.execute(
            select(SalidaBrigada, Comunidad.nombre)
            .join(Comunidad, Comunidad.id == SalidaBrigada.comunidad_id)
            .where(SalidaBrigada.actividad_id == actividad.id)
            .order_by(SalidaBrigada.fecha_salida, Comunidad.nombre)
        )
    )
    pagadas = set(session.scalars(_pagadas([s.id for s, _ in salidas])))
    con_puntos = personas_con_puntos(session, actividad.id)
    advertencias = []
    detalle = []
    for salida, comunidad in salidas:
        puntos = con_puntos.get(salida.comunidad_id, 0)
        if salida.estado == "REALIZADA" and salida.participantes != puntos:
            advertencias.append(
                f"{comunidad}: {salida.participantes} participantes y {puntos} personas con "
                "puntos registrados"
            )
        detalle.append({
            "id": salida.id,
            "version": salida.version,
            "comunidad_id": salida.comunidad_id,
            "comunidad": comunidad,
            "tipo_brigada": salida.tipo_brigada,
            "plazas": salida.plazas,
            "fecha_salida": salida.fecha_salida,
            "fecha_regreso": salida.fecha_regreso,
            "participantes": salida.participantes,
            "personas_con_puntos": puntos,
            "estado": salida.estado,
            "motivo_cancelacion": salida.motivo_cancelacion,
            "tarifa_id": salida.tarifa_id,
            "costo_previsto": salida.costo_previsto,
            "costo_real": salida.costo_real,
            "precio_confirmado": salida.precio_confirmado_en is not None,
            "precio_confirmado_en": salida.precio_confirmado_en,
            "excepcion_cupo_motivo": salida.excepcion_cupo_motivo,
            "pagada": salida.id in pagadas,
            "simulado": salida.simulado,
        })
    codigo = session.scalar(select(Periodo.codigo).where(Periodo.id == actividad.periodo_id))
    return {
        "id": actividad.id,
        "version": actividad.version,
        "periodo": codigo,
        "nombre": actividad.nombre,
        "fecha_inicio": actividad.fecha_inicio,
        "fecha_fin": actividad.fecha_fin,
        "estado": actividad.estado,
        "motivo_cancelacion": actividad.motivo_cancelacion,
        "simulado": actividad.simulado,
        "salidas": detalle,
        "advertencias": advertencias,
    }


def listar_brigadas(session: Session, periodo_id: int) -> list[dict[str, Any]]:
    return [
        detalle_brigada(session, a)
        for a in session.scalars(
            select(Actividad)
            .where(Actividad.periodo_id == periodo_id, Actividad.tipo == "BRIGADA")
            .order_by(Actividad.fecha_inicio, Actividad.id)
        )
    ]


def obtener_brigada(session: Session, actividad_id: int, *, bloquear: bool = False) -> Actividad:
    consulta = select(Actividad).where(Actividad.id == actividad_id, Actividad.tipo == "BRIGADA")
    if bloquear:
        consulta = consulta.with_for_update().execution_options(populate_existing=True)
    actividad = session.scalar(consulta)
    if actividad is None:
        raise NoEncontradoError("No existe esa brigada")
    return actividad


def _salida(session: Session, salida_id: int) -> tuple[SalidaBrigada, Actividad]:
    fila = session.execute(
        select(SalidaBrigada, Actividad)
        .join(Actividad, Actividad.id == SalidaBrigada.actividad_id)
        .where(SalidaBrigada.id == salida_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).first()
    if fila is None:
        raise NoEncontradoError("No existe esa salida")
    return fila[0], fila[1]


# --- Reglas -------------------------------------------------------------------------


def _presupuesto_programable(session: Session, periodo_id: int) -> PresupuestoSemestral:
    periodo = session.get(Periodo, periodo_id)
    if periodo is None:
        raise NoEncontradoError("No existe el semestre")
    if periodo.estado == EstadoPeriodo.CERRADO:
        raise ReglaDeNegocioError(
            f"El semestre {periodo.codigo} está cerrado en Voluntariado; no se programan brigadas"
        )
    presupuesto = bloquear_presupuesto(session, periodo.codigo)
    exigir_finanzas_abiertas(presupuesto)
    return presupuesto


def _tarifa_vigente(
    session: Session, periodo_id: int, comunidad_id: int, tipo: str, plazas: int
) -> TarifaTransporte | None:
    return session.scalar(
        select(TarifaTransporte).where(
            TarifaTransporte.periodo_id == periodo_id,
            TarifaTransporte.comunidad_id == comunidad_id,
            TarifaTransporte.tipo_brigada == tipo,
            TarifaTransporte.plazas == plazas,
            TarifaTransporte.reemplazada_en.is_(None),
        )
    )


def _validar_salida(
    session: Session, periodo: Periodo, datos: DatosSalida, campo: str
) -> tuple[list[dict], list[str], TarifaTransporte | None]:
    errores: list[dict] = []
    advertencias: list[str] = []
    comunidad = session.get(Comunidad, datos.comunidad_id)
    if comunidad is None:
        return [{"campo": campo, "detalle": "No existe esa comunidad"}], [], None
    nombre = comunidad.nombre
    if datos.tipo_brigada not in TipoBrigada.__members__:
        errores.append({"campo": campo, "detalle": "El tipo de brigada es SIMPLE o DOBLE"})
        return errores, advertencias, None
    dias = (datos.fecha_regreso - datos.fecha_salida).days
    if datos.tipo_brigada == TipoBrigada.SIMPLE and dias != 0:
        errores.append({"campo": campo, "detalle": f"{nombre}: la simple es de un solo día"})
    if datos.tipo_brigada == TipoBrigada.DOBLE and dias != 1:
        errores.append({"campo": campo, "detalle": f"{nombre}: la doble es de dos días seguidos"})
    if not 1 <= datos.plazas <= 60:
        errores.append({"campo": campo, "detalle": "Las plazas van de 1 a 60"})
    tarifa = _tarifa_vigente(
        session, periodo.id, datos.comunidad_id, datos.tipo_brigada, datos.plazas
    )
    if tarifa is None:
        errores.append({
            "campo": campo,
            "detalle": f"{nombre} {datos.tipo_brigada.lower()} de {datos.plazas} plazas no "
                       "tiene tarifa vigente",
        })
    habitual = SABADO if datos.tipo_brigada == TipoBrigada.DOBLE else DIA_HABITUAL.get(nombre)
    if habitual is not None and datos.fecha_salida.weekday() != habitual:
        advertencias.append(
            f"{nombre}: sale en {DIAS[datos.fecha_salida.weekday()]}; lo habitual es "
            f"{DIAS[habitual]}"
        )
    if periodo.fecha_corte and datos.fecha_salida <= periodo.fecha_corte:
        advertencias.append(
            f"{nombre}: la fecha es anterior al corte ({periodo.fecha_corte.isoformat()}); "
            "sus puntos no se podrán registrar"
        )
    if (periodo.fecha_inicio and datos.fecha_salida < periodo.fecha_inicio) or (
        periodo.fecha_fin and datos.fecha_regreso > periodo.fecha_fin
    ):
        advertencias.append(f"{nombre}: la fecha queda fuera del semestre")
    return errores, advertencias, tarifa


def _advertencia_plan(session: Session, periodo_id: int, datos: DatosSalida, nuevas: int) -> str | None:
    planeadas = session.scalar(
        select(PlanTransporte.cantidad).where(
            PlanTransporte.periodo_id == periodo_id,
            PlanTransporte.comunidad_id == datos.comunidad_id,
            PlanTransporte.tipo_brigada == datos.tipo_brigada,
            PlanTransporte.plazas == datos.plazas,
        )
    ) or 0
    existentes = session.scalar(
        select(func.count())
        .select_from(SalidaBrigada)
        .join(Actividad, Actividad.id == SalidaBrigada.actividad_id)
        .where(
            Actividad.periodo_id == periodo_id,
            SalidaBrigada.comunidad_id == datos.comunidad_id,
            SalidaBrigada.tipo_brigada == datos.tipo_brigada,
            SalidaBrigada.plazas == datos.plazas,
        )
    )
    if existentes + nuevas > planeadas:
        nombre = session.get(Comunidad, datos.comunidad_id).nombre
        return (
            f"{nombre}: serían {existentes + nuevas} salidas {datos.tipo_brigada.lower()}s de "
            f"{datos.plazas} plazas y el plan tiene {planeadas}"
        )
    return None


def _ajustar_actividad(session: Session, actividad: Actividad, usuario_id: int) -> None:
    """Fechas y estado de la brigada a partir de sus salidas."""
    session.flush()
    salidas = list(
        session.scalars(select(SalidaBrigada).where(SalidaBrigada.actividad_id == actividad.id))
    )
    vivas = [s for s in salidas if s.estado != "CANCELADA"] or salidas
    inicio = min(s.fecha_salida for s in vivas)
    fin = max(s.fecha_regreso for s in vivas)
    estados = {s.estado for s in salidas}
    if estados == {"CANCELADA"}:
        estado, motivo = "CANCELADA", "Se cancelaron todas sus salidas"
    elif "PROGRAMADA" in estados:
        estado, motivo = "PROGRAMADA", None
    else:
        estado, motivo = "REALIZADA", None
    nuevos = {"fecha_inicio": inicio, "fecha_fin": fin, "estado": estado,
              "motivo_cancelacion": motivo}
    if any(getattr(actividad, k) != v for k, v in nuevos.items()):
        for clave, valor in nuevos.items():
            setattr(actividad, clave, valor)
        tocar(actividad, usuario_id)
        session.flush()


def _nueva_salida(
    actividad: Actividad, datos: DatosSalida, tarifa: TarifaTransporte, usuario_id: int
) -> SalidaBrigada:
    return SalidaBrigada(
        actividad_id=actividad.id,
        comunidad_id=datos.comunidad_id,
        tipo_brigada=datos.tipo_brigada,
        plazas=datos.plazas,
        fecha_salida=datos.fecha_salida,
        fecha_regreso=datos.fecha_regreso,
        tarifa_id=tarifa.id,
        costo_previsto=tarifa.monto,
        creado_por=usuario_id,
        actualizado_por=usuario_id,
    )


def _datos_auditoria(salida: SalidaBrigada) -> dict[str, Any]:
    return a_json({
        "comunidad_id": salida.comunidad_id, "tipo_brigada": salida.tipo_brigada,
        "plazas": salida.plazas, "fecha_salida": salida.fecha_salida.isoformat(),
        "fecha_regreso": salida.fecha_regreso.isoformat(), "estado": salida.estado,
        "participantes": salida.participantes, "costo_previsto": salida.costo_previsto,
        "costo_real": salida.costo_real,
    })


# --- Brigadas -----------------------------------------------------------------------


def crear_brigada(
    session: Session, *, periodo: str, nombre: str, salidas: list[DatosSalida], usuario_id: int
) -> Resultado:
    fila = session.scalar(select(Periodo).where(Periodo.codigo == periodo))
    if fila is None:
        raise NoEncontradoError(f"No existe el semestre {periodo}")
    _presupuesto_programable(session, fila.id)
    if not nombre.strip():
        raise ReglaDeNegocioError("El nombre de la brigada es obligatorio")
    errores: list[dict] = []
    advertencias: list[str] = []
    if not salidas:
        errores.append({"campo": "salidas", "detalle": "Agrega al menos una salida"})
    comunidades = [s.comunidad_id for s in salidas]
    if len(set(comunidades)) != len(comunidades):
        errores.append({"campo": "salidas", "detalle": "Una comunidad aparece dos veces"})
    tarifas = []
    for indice, datos in enumerate(salidas):
        e, a, tarifa = _validar_salida(session, fila, datos, f"salidas[{indice}]")
        errores += e
        advertencias += a
        tarifas.append(tarifa)
        if tarifa is not None:
            aviso = _advertencia_plan(session, fila.id, datos, 1)
            if aviso:
                advertencias.append(aviso)
    if errores:
        raise ValidacionError("No se programó la brigada", errores)

    actividad = Actividad(
        periodo_id=fila.id,
        tipo="BRIGADA",
        nombre=nombre.strip(),
        fecha_inicio=min(s.fecha_salida for s in salidas),
        fecha_fin=max(s.fecha_regreso for s in salidas),
        creado_por=usuario_id,
        actualizado_por=usuario_id,
    )
    session.add(actividad)
    session.flush()
    for datos, tarifa in zip(salidas, tarifas, strict=True):
        session.add(_nueva_salida(actividad, datos, tarifa, usuario_id))
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="PROGRAMAR_BRIGADA",
        entidad="actividades",
        entidad_id=actividad.id,
        despues=a_json({
            "nombre": actividad.nombre,
            "salidas": [
                {"comunidad_id": s.comunidad_id, "tipo_brigada": s.tipo_brigada,
                 "plazas": s.plazas, "fecha_salida": s.fecha_salida.isoformat(),
                 "costo_previsto": t.monto}
                for s, t in zip(salidas, tarifas, strict=True)
            ],
        }),
    )
    return Resultado(advertencias=advertencias, datos={"actividad": actividad})


def editar_brigada(
    session: Session, actividad_id: int, *, version: int, nombre: str, usuario_id: int
) -> Actividad:
    actividad = obtener_brigada(session, actividad_id, bloquear=True)
    exigir_version(actividad, version)
    if actividad.estado != "PROGRAMADA":
        raise ReglaDeNegocioError("Solo se edita una brigada programada")
    _presupuesto_programable(session, actividad.periodo_id)
    nombre = nombre.strip()
    if not nombre:
        raise ReglaDeNegocioError("El nombre de la brigada es obligatorio")
    if nombre == actividad.nombre:
        return actividad
    antes = actividad.nombre
    actividad.nombre = nombre
    tocar(actividad, usuario_id)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="EDITAR_BRIGADA", entidad="actividades",
        entidad_id=actividad.id, antes={"nombre": antes}, despues={"nombre": nombre},
    )
    return actividad


def agregar_salida(
    session: Session, actividad_id: int, *, version: int, datos: DatosSalida, usuario_id: int
) -> Resultado:
    actividad = obtener_brigada(session, actividad_id, bloquear=True)
    exigir_version(actividad, version)
    if actividad.estado != "PROGRAMADA":
        raise ReglaDeNegocioError("Solo se agregan salidas a una brigada programada")
    _presupuesto_programable(session, actividad.periodo_id)
    if session.scalar(
        select(SalidaBrigada.id).where(
            SalidaBrigada.actividad_id == actividad.id,
            SalidaBrigada.comunidad_id == datos.comunidad_id,
        )
    ):
        raise ConflictoError("Esa comunidad ya tiene salida en la brigada")
    periodo = session.get(Periodo, actividad.periodo_id)
    errores, advertencias, tarifa = _validar_salida(session, periodo, datos, "salida")
    if errores:
        raise ValidacionError("No se agregó la salida", errores)
    aviso = _advertencia_plan(session, periodo.id, datos, 1)
    if aviso:
        advertencias.append(aviso)
    salida = _nueva_salida(actividad, datos, tarifa, usuario_id)
    session.add(salida)
    session.flush()
    _ajustar_actividad(session, actividad, usuario_id)
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="AGREGAR_SALIDA", entidad="salidas_brigada",
        entidad_id=salida.id, despues=_datos_auditoria(salida),
    )
    return Resultado(advertencias=advertencias, datos={"actividad": actividad, "salida": salida})


# --- Salidas ------------------------------------------------------------------------


def _exigir_programada(salida: SalidaBrigada) -> None:
    if salida.estado != "PROGRAMADA":
        raise ConflictoError(f"La salida ya está {salida.estado.lower()}")


def editar_salida(
    session: Session, salida_id: int, *, version: int, cambios: dict[str, Any], usuario_id: int
) -> Resultado:
    """Fechas, tipo, plazas y participantes confirmados de una salida programada. Cambiar
    tipo o plazas copia la tarifa vigente y quita la confirmación del precio."""
    salida, actividad = _salida(session, salida_id)
    exigir_version(salida, version)
    _exigir_programada(salida)
    _presupuesto_programable(session, actividad.periodo_id)
    cambios = {k: v for k, v in cambios.items() if getattr(salida, k) != v}
    if not cambios:
        return Resultado(datos={"salida": salida, "actividad": actividad})
    antes = _datos_auditoria(salida)
    participantes = cambios.pop("participantes", salida.participantes)
    datos = DatosSalida(
        comunidad_id=salida.comunidad_id,
        tipo_brigada=cambios.get("tipo_brigada", salida.tipo_brigada),
        plazas=cambios.get("plazas", salida.plazas),
        fecha_salida=cambios.get("fecha_salida", salida.fecha_salida),
        fecha_regreso=cambios.get("fecha_regreso", salida.fecha_regreso),
    )
    periodo = session.get(Periodo, actividad.periodo_id)
    errores, advertencias, tarifa = _validar_salida(session, periodo, datos, "salida")
    if participantes is not None and participantes < 0:
        errores.append({"campo": "participantes", "detalle": "No puede ser negativo"})
    if errores:
        raise ValidacionError("No se cambió la salida", errores)
    if participantes is not None and participantes > datos.plazas:
        advertencias.append(f"Hay {participantes} participantes para {datos.plazas} plazas")
    cambia_servicio = (datos.tipo_brigada, datos.plazas) != (salida.tipo_brigada, salida.plazas)
    if cambia_servicio:
        aviso = _advertencia_plan(session, periodo.id, datos, 1)
        if aviso:
            advertencias.append(aviso)
        if salida.precio_confirmado_en is not None:
            advertencias.append("Cambió el servicio: el precio confirmado se quitó")
        salida.tarifa_id = tarifa.id
        salida.costo_previsto = tarifa.monto
        salida.precio_confirmado_en = None
        salida.precio_confirmado_por = None
    salida.tipo_brigada = datos.tipo_brigada
    salida.plazas = datos.plazas
    salida.fecha_salida = datos.fecha_salida
    salida.fecha_regreso = datos.fecha_regreso
    salida.participantes = participantes
    tocar(salida, usuario_id)
    _ajustar_actividad(session, actividad, usuario_id)
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="EDITAR_SALIDA", entidad="salidas_brigada",
        entidad_id=salida.id, antes=antes, despues=_datos_auditoria(salida),
    )
    return Resultado(advertencias=advertencias, datos={"salida": salida, "actividad": actividad})


def confirmar_precio(
    session: Session,
    salida_id: int,
    *,
    version: int,
    costo: Decimal | None,
    motivo: str | None,
    usuario_id: int,
) -> Resultado:
    """Fija el precio acordado con el proveedor. Cambiar un precio ya confirmado necesita
    motivo. A partir de aquí, una tarifa nueva ya no cambia esta salida."""
    salida, actividad = _salida(session, salida_id)
    exigir_version(salida, version)
    _exigir_programada(salida)
    _presupuesto_programable(session, actividad.periodo_id)
    costo = salida.costo_previsto if costo is None else costo
    if costo < 0:
        raise ReglaDeNegocioError("El precio no puede ser negativo")
    motivo = (motivo or "").strip() or None
    confirmado = salida.precio_confirmado_en is not None
    if confirmado and costo == salida.costo_previsto:
        return Resultado(datos={"salida": salida, "actividad": actividad})
    if confirmado and motivo is None:
        raise ReglaDeNegocioError("El precio ya estaba confirmado: indica el motivo del cambio")
    antes = {"costo_previsto": salida.costo_previsto, "precio_confirmado": confirmado}
    momento = ahora()
    salida.costo_previsto = costo
    salida.precio_confirmado_en = momento
    salida.precio_confirmado_por = usuario_id
    tocar(salida, usuario_id, momento)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="CONFIRMAR_PRECIO_SALIDA",
        entidad="salidas_brigada", entidad_id=salida.id, antes=a_json(antes),
        despues=a_json({"costo_previsto": costo, "precio_confirmado": True, "motivo": motivo}),
    )
    advertencias = []
    tarifa = session.get(TarifaTransporte, salida.tarifa_id)
    if tarifa is not None and costo != tarifa.monto:
        advertencias.append(f"El precio confirmado es distinto de la tarifa ({tarifa.monto})")
    return Resultado(advertencias=advertencias, datos={"salida": salida, "actividad": actividad})


def cancelar_salida(
    session: Session, salida_id: int, *, version: int, motivo: str, usuario_id: int
) -> Resultado:
    salida, actividad = _salida(session, salida_id)
    exigir_version(salida, version)
    _exigir_programada(salida)
    _presupuesto_programable(session, actividad.periodo_id)
    motivo = (motivo or "").strip()
    if not motivo:
        raise ReglaDeNegocioError("Indica el motivo de la cancelación")
    antes = _datos_auditoria(salida)
    salida.estado = "CANCELADA"
    salida.motivo_cancelacion = motivo
    tocar(salida, usuario_id)
    _ajustar_actividad(session, actividad, usuario_id)
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="CANCELAR_SALIDA", entidad="salidas_brigada",
        entidad_id=salida.id, antes=antes, despues={**_datos_auditoria(salida), "motivo": motivo},
    )
    return Resultado(datos={"salida": salida, "actividad": actividad})


def realizar_salida(
    session: Session,
    salida_id: int,
    *,
    version: int,
    participantes: int,
    costo_real: Decimal | None,
    excepcion_motivo: str | None,
    usuario_id: int,
) -> Resultado:
    """Marca la salida como realizada. Con menos participantes que el cupo mínimo, Mesa
    debe autorizar la excepción con un motivo; la salida nunca se cancela sola. No crea
    puntos."""
    salida, actividad = _salida(session, salida_id)
    exigir_version(salida, version)
    _exigir_programada(salida)
    presupuesto = _presupuesto_programable(session, actividad.periodo_id)
    if participantes < 0:
        raise ReglaDeNegocioError("Los participantes no pueden ser negativos")
    costo = salida.costo_previsto if costo_real is None else costo_real
    if costo < 0:
        raise ReglaDeNegocioError("El costo real no puede ser negativo")
    excepcion = (excepcion_motivo or "").strip() or None
    advertencias = []
    if participantes < presupuesto.cupo_minimo:
        if excepcion is None:
            raise ReglaDeNegocioError(
                f"Hay {participantes} participantes y el mínimo es {presupuesto.cupo_minimo}. "
                "Para realizarla de todos modos, indica el motivo de la excepción; si no, "
                "cancela la salida"
            )
        advertencias.append(
            f"Realizada por excepción con {participantes} participantes "
            f"(mínimo {presupuesto.cupo_minimo})"
        )
    else:
        excepcion = None
    if participantes > salida.plazas:
        advertencias.append(f"Hay {participantes} participantes para {salida.plazas} plazas")
    if salida.fecha_salida > date.today():
        advertencias.append("La fecha de salida todavía no llega")
    if costo != salida.costo_previsto:
        advertencias.append(f"El costo real es distinto del previsto ({salida.costo_previsto})")
    antes = _datos_auditoria(salida)
    salida.estado = "REALIZADA"
    salida.participantes = participantes
    salida.costo_real = costo
    salida.excepcion_cupo_motivo = excepcion
    salida.excepcion_cupo_por = usuario_id if excepcion else None
    tocar(salida, usuario_id)
    _ajustar_actividad(session, actividad, usuario_id)
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="REALIZAR_SALIDA", entidad="salidas_brigada",
        entidad_id=salida.id, antes=antes,
        despues={**_datos_auditoria(salida), "excepcion_cupo_motivo": excepcion},
    )
    return Resultado(advertencias=advertencias, datos={"salida": salida, "actividad": actividad})


# --- Pago semanal de transporte ------------------------------------------------------


def lunes(fecha: date) -> date:
    return fecha - timedelta(days=fecha.weekday())


def por_pagar(session: Session, periodo_id: int, *, hasta: date | None) -> list[dict[str, Any]]:
    """Salidas realizadas sin pago vigente, agrupadas por semana (de lunes a domingo)."""
    consulta = (
        select(SalidaBrigada, Comunidad.nombre, Actividad.nombre)
        .join(Actividad, Actividad.id == SalidaBrigada.actividad_id)
        .join(Comunidad, Comunidad.id == SalidaBrigada.comunidad_id)
        .where(
            Actividad.periodo_id == periodo_id,
            SalidaBrigada.estado == "REALIZADA",
            SalidaBrigada.costo_real > 0,
            SalidaBrigada.id.not_in(_pagadas()),
        )
        .order_by(SalidaBrigada.fecha_salida, Comunidad.nombre)
    )
    if hasta is not None:
        consulta = consulta.where(SalidaBrigada.fecha_salida <= hasta)
    semanas: dict[date, list[dict[str, Any]]] = defaultdict(list)
    for salida, comunidad, brigada in session.execute(consulta):
        semanas[lunes(salida.fecha_salida)].append({
            "id": salida.id, "brigada": brigada, "comunidad": comunidad,
            "tipo_brigada": salida.tipo_brigada, "fecha_salida": salida.fecha_salida,
            "participantes": salida.participantes, "costo_real": salida.costo_real,
        })
    return [
        {"semana": semana, "salidas": salidas,
         "total": dinero(sum((s["costo_real"] for s in salidas), CERO))}
        for semana, salidas in sorted(semanas.items())
    ]


def pagar_transporte(
    session: Session,
    *,
    fecha: date,
    salida_ids: list[int],
    proveedor: str,
    referencia: str | None,
    nota: str | None,
    usuario_id: int,
) -> Resultado:
    """Un gasto TRANSPORTE con una asignación por salida (su costo real) y su egreso de
    la caja central. Las salidas se bloquean: dos pagos de la misma salida no pasan."""
    if not salida_ids:
        raise ReglaDeNegocioError("Indica las salidas que se pagan")
    if len(set(salida_ids)) != len(salida_ids):
        raise ReglaDeNegocioError("Una salida aparece dos veces")
    if not proveedor.strip():
        raise ReglaDeNegocioError("Indica el proveedor")
    filas = session.execute(
        select(SalidaBrigada, Actividad.periodo_id)
        .join(Actividad, Actividad.id == SalidaBrigada.actividad_id)
        .where(SalidaBrigada.id.in_(salida_ids))
        .order_by(SalidaBrigada.id)
        .with_for_update(of=SalidaBrigada)
        .execution_options(populate_existing=True)
    ).all()
    if len(filas) != len(salida_ids):
        raise NoEncontradoError("Alguna de las salidas no existe")
    periodos = {periodo_id for _, periodo_id in filas}
    if len(periodos) != 1:
        raise ReglaDeNegocioError("Las salidas de un pago deben ser del mismo semestre")
    periodo_id = periodos.pop()
    periodo = session.get(Periodo, periodo_id)
    exigir_finanzas_abiertas(bloquear_presupuesto(session, periodo.codigo))
    salidas = [s for s, _ in filas]
    errores = [
        {"campo": f"salida {s.id}", "detalle": f"La salida está {s.estado.lower()}, no realizada"}
        for s in salidas if s.estado != "REALIZADA"
    ]
    errores += [
        {"campo": f"salida {s.id}", "detalle": "Su costo real es 0; no necesita pago"}
        for s in salidas if s.estado == "REALIZADA" and s.costo_real == 0
    ]
    for salida_id in session.scalars(_pagadas(salida_ids)):
        errores.append({"campo": f"salida {salida_id}", "detalle": "Ya tiene un pago de transporte"})
    if errores:
        raise ValidacionError("No se registró el pago", errores)
    advertencias = []
    if fecha < max(s.fecha_regreso for s in salidas):
        advertencias.append("La fecha del pago es anterior a alguna de las salidas")
    total = dinero(sum((s.costo_real for s in salidas), CERO))
    primera = min(s.fecha_salida for s in salidas)
    ultima = max(s.fecha_regreso for s in salidas)
    gasto = Gasto(
        categoria="TRANSPORTE",
        monto=total,
        fecha=fecha,
        periodo_id=periodo_id,
        descripcion=f"Transporte: {len(salidas)} salidas del {primera.isoformat()} al "
                    f"{ultima.isoformat()}",
        proveedor=proveedor.strip(),
        creado_por=usuario_id,
        actualizado_por=usuario_id,
    )
    session.add(gasto)
    session.flush()
    for salida in salidas:
        session.add(AsignacionGasto(gasto_id=gasto.id, monto=salida.costo_real,
                                    salida_brigada_id=salida.id))
    movimiento = MovimientoCaja(
        fecha=fecha, periodo_id=periodo_id, tipo="EGRESO", monto=total, cuenta="CENTRAL",
        gasto_id=gasto.id, referencia=(referencia or "").strip() or None,
        nota=(nota or "").strip() or None, creado_por=usuario_id,
    )
    session.add(movimiento)
    session.flush()
    registrar_auditoria(
        session, usuario_id=usuario_id, accion="PAGAR_TRANSPORTE", entidad="gastos",
        entidad_id=gasto.id,
        despues=a_json({"monto": total, "fecha": fecha.isoformat(), "salidas": salida_ids,
                        "movimiento_caja_id": movimiento.id}),
    )
    return Resultado(advertencias=advertencias,
                     datos={"gasto": gasto, "movimiento": movimiento, "salidas": salidas})
