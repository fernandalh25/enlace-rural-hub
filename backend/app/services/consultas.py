"""Consultas para las pantallas, filtradas según lo que puede ver cada rol.

El rol, la comunidad y el microproyecto de quien consulta vienen de su sesión.
Los de las demás personas se leen de la base. Una persona fuera del alcance se
trata como inexistente (404) para no revelar que existe.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, false, func, or_, select, true
from sqlalchemy.orm import Session, aliased

from app.auth.permisos import ALCANCE_PUNTOS, AlcancePuntos
from app.auth.seguridad import Sesion
from app.models import (
    Comunidad,
    CorteImportado,
    Integrante,
    IntegranteMicroproyecto,
    IntegrantePeriodo,
    IntegranteRol,
    LoteMovimientos,
    Microproyecto,
    MovimientoPuntos,
    Periodo,
    ReglaPuntuacion,
    Rol,
    TipoMovimiento,
    Usuario,
    saldos_puntos,
)
from app.models.enums import CodigoRol, CodigoTipo, EstadoPeriodo
from app.services.errores import NoEncontradoError
from app.services.integrantes import normalizar_nombre

COLUMNA_ANTERIORES = "Periodos anteriores"
_CORTE_POR_TIPO = {
    CodigoTipo.BRIGADA_SIMPLE: CorteImportado.simples,
    CodigoTipo.BRIGADA_DOBLE: CorteImportado.dobles,
    CodigoTipo.EVENTO_RECAUDACION: CorteImportado.recaudaciones,
    CodigoTipo.AUSENCIA_SIMPLE: CorteImportado.ausencias_simples,
    CodigoTipo.AUSENCIA_DOBLE: CorteImportado.ausencias_dobles,
    CodigoTipo.AUSENCIA_EVENTO: CorteImportado.ausencias_eventos,
    CodigoTipo.FASE_CONTACTO: CorteImportado.dias_fase,
}


def es_mesa(sesion: Sesion) -> bool:
    return sesion.rol == CodigoRol.MESA


def resolver_periodo(session: Session, codigo: str | None) -> Periodo:
    """Sin código: el periodo abierto o, si no hay, el último cerrado (solo consulta)."""
    if codigo:
        periodo = session.scalar(select(Periodo).where(Periodo.codigo == codigo))
    else:
        periodo = session.scalar(
            select(Periodo)
            .where(Periodo.estado != EstadoPeriodo.PLANEADO)
            # El abierto primero; luego el más reciente (en un año, O va después de P).
            .order_by(
                (Periodo.estado == EstadoPeriodo.ABIERTO).desc(),
                Periodo.anio.desc(),
                Periodo.temporada.asc(),
            )
            .limit(1)
        )
    if periodo is None:
        raise NoEncontradoError("El periodo no existe" if codigo else "No hay periodos")
    return periodo


def _rol_actual():
    return (
        select(
            IntegranteRol.integrante_id,
            Rol.codigo.label("rol"),
            Rol.nombre.label("rol_nombre"),
            IntegranteRol.desde.label("rol_desde"),
        )
        .join(Rol, Rol.id == IntegranteRol.rol_id)
        .where(IntegranteRol.hasta.is_(None))
        .subquery("rol_actual")
    )


def _microproyecto_actual():
    return (
        select(
            IntegranteMicroproyecto.integrante_id,
            Microproyecto.id.label("microproyecto_id"),
            Microproyecto.codigo.label("microproyecto"),
            IntegranteMicroproyecto.desde.label("microproyecto_desde"),
        )
        .join(Microproyecto, Microproyecto.id == IntegranteMicroproyecto.microproyecto_id)
        .where(IntegranteMicroproyecto.hasta.is_(None))
        .subquery("microproyecto_actual")
    )


def _filtro_alcance(sesion: Sesion, rol, mp) -> ColumnElement[bool]:
    propio = Integrante.id == sesion.integrante_id
    match ALCANCE_PUNTOS[sesion.rol]:
        case AlcancePuntos.TODOS:
            return true()
        case AlcancePuntos.PROPIO:
            return propio
        case AlcancePuntos.EQUIPO:
            if sesion.microproyecto_id is None:
                return propio
            return or_(
                propio,
                and_(
                    Integrante.comunidad_id == sesion.comunidad_id,
                    mp.c.microproyecto_id == sesion.microproyecto_id,
                    rol.c.rol == CodigoRol.VOLUNTARIADO.value,
                ),
            )
        case AlcancePuntos.COMUNIDAD:
            return or_(
                propio,
                and_(
                    Integrante.comunidad_id == sesion.comunidad_id,
                    rol.c.rol.is_distinct_from(CodigoRol.MESA.value),
                ),
            )
    return false()


def _personas_visibles(sesion: Sesion, periodo_id: int) -> Select:
    rol, mp = _rol_actual(), _microproyecto_actual()
    return (
        select(
            Integrante.id,
            Integrante.nombre,
            Integrante.activo,
            Integrante.comunidad_id,
            Comunidad.nombre.label("comunidad"),
            mp.c.microproyecto_id,
            mp.c.microproyecto,
            mp.c.microproyecto_desde,
            rol.c.rol,
            rol.c.rol_nombre,
            rol.c.rol_desde,
            saldos_puntos.c.puntos_iniciales,
            saldos_puntos.c.puntos_acumulados,
            saldos_puntos.c.puntos_pendientes,
        )
        .join(Comunidad, Comunidad.id == Integrante.comunidad_id)
        .outerjoin(rol, rol.c.integrante_id == Integrante.id)
        .outerjoin(mp, mp.c.integrante_id == Integrante.id)
        .outerjoin(
            saldos_puntos,
            and_(
                saldos_puntos.c.integrante_id == Integrante.id,
                saldos_puntos.c.periodo_id == periodo_id,
            ),
        )
        .where(_filtro_alcance(sesion, rol, mp))
    )


def verificar_visible(session: Session, sesion: Sesion, integrante_id: int) -> None:
    rol, mp = _rol_actual(), _microproyecto_actual()
    visible = session.scalar(
        select(Integrante.id)
        .outerjoin(rol, rol.c.integrante_id == Integrante.id)
        .outerjoin(mp, mp.c.integrante_id == Integrante.id)
        .where(Integrante.id == integrante_id, _filtro_alcance(sesion, rol, mp))
    )
    if visible is None:
        raise NoEncontradoError("La persona no existe")


def _redondear(valor: Decimal | None, decimales: str = "0.01") -> Decimal | None:
    return None if valor is None else valor.quantize(Decimal(decimales), ROUND_HALF_UP)


# ---------------------------------------------------------------- Listado


def listar(
    session: Session,
    sesion: Sesion,
    *,
    periodo: Periodo,
    busqueda: str | None,
    comunidad_id: int | None,
    microproyecto_id: int | None,
    rol: CodigoRol | None,
    activo: bool | None,
    pagina: int,
    por_pagina: int,
) -> dict[str, Any]:
    consulta = _personas_visibles(sesion, periodo.id)
    columnas = consulta.selected_columns
    if busqueda and (texto := normalizar_nombre(busqueda)):
        consulta = consulta.where(Integrante.nombre_normalizado.contains(texto, autoescape=True))
    if comunidad_id is not None:
        consulta = consulta.where(Integrante.comunidad_id == comunidad_id)
    if microproyecto_id is not None:
        consulta = consulta.where(columnas.microproyecto_id == microproyecto_id)
    if rol is not None:
        consulta = consulta.where(columnas.rol == rol.value)
    if activo is not None:
        consulta = consulta.where(Integrante.activo.is_(activo))

    sub = consulta.subquery()
    personas, con_pendientes, promedio = session.execute(
        select(
            func.count(),
            func.count().filter(sub.c.puntos_pendientes > 0),
            func.avg(sub.c.puntos_pendientes),
        ).select_from(sub)
    ).one()
    filas = session.execute(
        consulta.order_by(Integrante.nombre_normalizado, Integrante.id)
        .limit(por_pagina)
        .offset((pagina - 1) * por_pagina)
    ).mappings()
    return {
        "periodo": periodo.codigo,
        "pagina": pagina,
        "por_pagina": por_pagina,
        "resumen": {
            "personas": personas,
            "con_puntos_pendientes": con_pendientes,
            "promedio_pendientes": _redondear(promedio),
        },
        "elementos": [dict(fila) for fila in filas],
    }


# ---------------------------------------------------------------- Expediente


def _avance_semestre(
    session: Session, integrante_id: int, periodo: Periodo
) -> tuple[Decimal, Decimal | None]:
    """Puntos que cuentan para la meta del semestre y lo que debía al empezarlo.

    Suma los movimientos de los tipos con `cuenta_para_meta` (los reversos tienen el
    mismo tipo y restan solos) y, si la persona se importó en este periodo, los conteos
    del archivo por los pesos del periodo. El saldo no cambia: esto solo mide el avance.
    """
    reglas = {
        codigo: peso
        for codigo, peso in session.execute(
            select(TipoMovimiento.codigo, ReglaPuntuacion.puntos_por_unidad)
            .join(ReglaPuntuacion, ReglaPuntuacion.tipo_id == TipoMovimiento.id)
            .where(ReglaPuntuacion.periodo_id == periodo.id, ReglaPuntuacion.cuenta_para_meta)
        )
    }
    movimientos = session.scalar(
        select(func.coalesce(func.sum(MovimientoPuntos.puntos), 0))
        .join(IntegrantePeriodo, IntegrantePeriodo.id == MovimientoPuntos.integrante_periodo_id)
        .join(TipoMovimiento, TipoMovimiento.id == MovimientoPuntos.tipo_id)
        .where(
            IntegrantePeriodo.integrante_id == integrante_id,
            IntegrantePeriodo.periodo_id == periodo.id,
            TipoMovimiento.codigo.in_(reglas.keys()),
        )
    )
    columnas = {codigo: _CORTE_POR_TIPO[codigo] for codigo in reglas if codigo in _CORTE_POR_TIPO}
    corte = session.execute(
        select(CorteImportado.inicio_origen, *columnas.values())
        .join(IntegrantePeriodo, IntegrantePeriodo.id == CorteImportado.integrante_periodo_id)
        .where(
            IntegrantePeriodo.integrante_id == integrante_id,
            IntegrantePeriodo.periodo_id == periodo.id,
        )
    ).one_or_none()
    if corte is None:
        return Decimal(movimientos), None
    importados = sum(
        (Decimal(conteo or 0) * reglas[codigo] for codigo, conteo in zip(columnas, corte[1:])),
        Decimal(0),
    )
    return Decimal(movimientos) + importados, corte[0]


def _progreso(
    session: Session, integrante_id: int, periodo: Periodo, saldo: dict[str, Any]
) -> dict[str, Any] | None:
    if saldo["puntos_pendientes"] is None:
        return None
    meta_liberacion = periodo.puntos_nuevo_ingreso
    pendientes = saldo["puntos_pendientes"]
    puntos_semestre, inicio_importado = _avance_semestre(session, integrante_id, periodo)
    # Lo que debía al empezar el semestre. En una carga, "Debes" ya descuenta lo hecho en
    # el semestre, así que se usa el inicio que venía en el archivo.
    inicio = saldo["puntos_iniciales"] if inicio_importado is None else inicio_importado

    def porcentaje(valor: Decimal) -> Decimal:
        return _redondear(min(max(valor * 100, Decimal(0)), Decimal(100)), "0.1")

    meta = semestre = None
    cumplida = pendientes <= 0
    if periodo.meta_semestre is not None:
        meta = max(min(periodo.meta_semestre, inicio), Decimal(0))
        cumplida = cumplida or meta == 0 or puntos_semestre >= meta
        if meta:
            semestre = Decimal(100) if pendientes <= 0 else porcentaje(puntos_semestre / meta)
    return {
        "meta_liberacion": meta_liberacion,
        "liberacion_pct": porcentaje((meta_liberacion - pendientes) / meta_liberacion),
        "meta_semestre": meta,
        "puntos_semestre": _redondear(puntos_semestre),
        "semestre_pct": semestre,
        "meta_semestre_cumplida": cumplida,
    }


def _orden_periodo(anio: int, temporada: str) -> tuple[int, int]:
    return anio, 0 if temporada == "P" else 1


def _resumen_actividades(
    session: Session, integrante_id: int, periodo: Periodo
) -> dict[str, Any]:
    tipos = session.execute(
        select(TipoMovimiento.codigo, TipoMovimiento.nombre, TipoMovimiento.unidad).order_by(
            TipoMovimiento.id
        )
    ).all()
    por_periodo = session.execute(
        select(
            Periodo.codigo,
            Periodo.anio,
            Periodo.temporada,
            TipoMovimiento.codigo.label("tipo"),
            func.sum(MovimientoPuntos.cantidad).label("cantidad"),
        )
        .join(IntegrantePeriodo, IntegrantePeriodo.id == MovimientoPuntos.integrante_periodo_id)
        .join(Periodo, Periodo.id == IntegrantePeriodo.periodo_id)
        .join(TipoMovimiento, TipoMovimiento.id == MovimientoPuntos.tipo_id)
        .where(IntegrantePeriodo.integrante_id == integrante_id)
        .group_by(Periodo.codigo, Periodo.anio, Periodo.temporada, TipoMovimiento.codigo)
    ).all()
    importado = session.execute(
        select(
            func.count().label("filas"),
            *(func.sum(col).label(tipo.value) for tipo, col in _CORTE_POR_TIPO.items()),
        )
        .join(IntegrantePeriodo, IntegrantePeriodo.id == CorteImportado.integrante_periodo_id)
        .where(IntegrantePeriodo.integrante_id == integrante_id)
    ).one()._mapping

    periodos = {(periodo.anio, periodo.temporada): periodo.codigo}
    periodos.update({(f.anio, f.temporada): f.codigo for f in por_periodo})
    codigos = [periodos[k] for k in sorted(periodos, key=lambda k: _orden_periodo(*k))]
    hay_importado = importado["filas"] > 0
    columnas = ([COLUMNA_ANTERIORES] if hay_importado else []) + codigos

    cantidades = {(f.codigo, f.tipo): f.cantidad for f in por_periodo}
    filas = []
    for tipo in tipos:
        valores: list[Decimal | None] = []
        if hay_importado:
            valor = importado.get(tipo.codigo)
            valores.append(None if valor is None else Decimal(valor))
        valores += [cantidades.get((codigo, tipo.codigo), Decimal(0)) for codigo in codigos]
        presentes = [v for v in valores if v is not None]
        if tipo.codigo == CodigoTipo.AJUSTE_PUNTOS and not any(presentes):
            continue
        filas.append(
            {
                "tipo": tipo.codigo,
                "nombre": tipo.nombre,
                "unidad": tipo.unidad,
                "valores": valores,
                "total": sum(presentes, Decimal(0)),
            }
        )
    return {"columnas": columnas, "filas": filas}


def expediente(
    session: Session, sesion: Sesion, integrante_id: int, periodo: Periodo
) -> dict[str, Any]:
    fila = session.execute(
        _personas_visibles(sesion, periodo.id).where(Integrante.id == integrante_id)
    ).mappings().one_or_none()
    if fila is None:
        raise NoEncontradoError("La persona no existe")

    origen = session.scalar(
        select(IntegrantePeriodo.origen).where(
            IntegrantePeriodo.integrante_id == integrante_id,
            IntegrantePeriodo.periodo_id == periodo.id,
        )
    )
    saldo = {
        k: fila[k] for k in ("puntos_iniciales", "puntos_acumulados", "puntos_pendientes")
    }
    corte = session.execute(
        select(
            Periodo.codigo.label("periodo"),
            CorteImportado.inicio_origen,
            CorteImportado.realizados_origen,
            CorteImportado.debes_origen,
        )
        .join(IntegrantePeriodo, IntegrantePeriodo.id == CorteImportado.integrante_periodo_id)
        .join(Periodo, Periodo.id == IntegrantePeriodo.periodo_id)
        .where(IntegrantePeriodo.integrante_id == integrante_id)
        .limit(1)
    ).mappings().one_or_none()

    resultado = {
        "id": fila["id"],
        "nombre": fila["nombre"],
        "activo": fila["activo"],
        "comunidad": {"id": fila["comunidad_id"], "nombre": fila["comunidad"]},
        "microproyecto": None
        if fila["microproyecto_id"] is None
        else {
            "id": fila["microproyecto_id"],
            "codigo": fila["microproyecto"],
            "desde": fila["microproyecto_desde"],
        },
        "rol": None
        if fila["rol"] is None
        else {"codigo": fila["rol"], "nombre": fila["rol_nombre"], "desde": fila["rol_desde"]},
        "periodo": periodo.codigo,
        "saldo": None if origen is None else {**saldo, "origen": origen},
        "progreso": _progreso(session, integrante_id, periodo, saldo),
        "resumen": _resumen_actividades(session, integrante_id, periodo),
        "corte_importado": None if corte is None else dict(corte),
        "puede_editar": es_mesa(sesion),
        "administracion": None,
    }
    if es_mesa(sesion):
        resultado["administracion"] = _administracion(session, integrante_id)
    return resultado


def _administracion(session: Session, integrante_id: int) -> dict[str, Any]:
    cuenta = session.execute(
        select(Usuario.email, Usuario.activo, Usuario.debe_cambiar_password).where(
            Usuario.integrante_id == integrante_id
        )
    ).mappings().one_or_none()
    roles = session.execute(
        select(Rol.codigo, Rol.nombre, IntegranteRol.desde, IntegranteRol.hasta)
        .join(Rol, Rol.id == IntegranteRol.rol_id)
        .where(IntegranteRol.integrante_id == integrante_id)
        .order_by(IntegranteRol.desde)
    ).mappings()
    microproyectos = session.execute(
        select(
            Microproyecto.codigo, IntegranteMicroproyecto.desde, IntegranteMicroproyecto.hasta
        )
        .join(Microproyecto, Microproyecto.id == IntegranteMicroproyecto.microproyecto_id)
        .where(IntegranteMicroproyecto.integrante_id == integrante_id)
        .order_by(IntegranteMicroproyecto.desde)
    ).mappings()
    return {
        "cuenta": None if cuenta is None else dict(cuenta),
        "historial_roles": [dict(r) for r in roles],
        "historial_microproyectos": [dict(m) for m in microproyectos],
    }


# ---------------------------------------------------------------- Movimientos


@dataclass
class FiltroMovimientos:
    integrante_id: int | None = None
    lote_id: Any = None
    movimiento_id: int | None = None
    periodo_id: int | None = None
    extra: list = field(default_factory=list)


CREADOR_ADMINISTRACION = "Administración del sistema"


def _consulta_movimientos(filtro: FiltroMovimientos) -> Select:
    reverso = aliased(MovimientoPuntos)
    creador = aliased(Integrante)
    consulta = (
        select(
            MovimientoPuntos.id,
            IntegrantePeriodo.integrante_id,
            Periodo.codigo.label("periodo"),
            TipoMovimiento.codigo.label("tipo"),
            TipoMovimiento.nombre.label("tipo_nombre"),
            MovimientoPuntos.clase,
            MovimientoPuntos.cantidad,
            MovimientoPuntos.peso_aplicado,
            MovimientoPuntos.puntos,
            MovimientoPuntos.fecha_actividad,
            MovimientoPuntos.motivo,
            MovimientoPuntos.lote_id,
            LoteMovimientos.descripcion.label("lote_descripcion"),
            MovimientoPuntos.revierte_id,
            select(reverso.id)
            .where(reverso.revierte_id == MovimientoPuntos.id)
            .exists()
            .label("revertido"),
            MovimientoPuntos.creado_en,
            func.coalesce(creador.nombre, CREADOR_ADMINISTRACION).label("creado_por_nombre"),
        )
        .join(IntegrantePeriodo, IntegrantePeriodo.id == MovimientoPuntos.integrante_periodo_id)
        .join(Periodo, Periodo.id == IntegrantePeriodo.periodo_id)
        .join(TipoMovimiento, TipoMovimiento.id == MovimientoPuntos.tipo_id)
        .outerjoin(LoteMovimientos, LoteMovimientos.id == MovimientoPuntos.lote_id)
        .join(Usuario, Usuario.id == MovimientoPuntos.creado_por)
        .outerjoin(creador, creador.id == Usuario.integrante_id)
    )
    if filtro.integrante_id is not None:
        consulta = consulta.where(IntegrantePeriodo.integrante_id == filtro.integrante_id)
    if filtro.lote_id is not None:
        consulta = consulta.where(MovimientoPuntos.lote_id == filtro.lote_id)
    if filtro.movimiento_id is not None:
        consulta = consulta.where(MovimientoPuntos.id == filtro.movimiento_id)
    if filtro.periodo_id is not None:
        consulta = consulta.where(IntegrantePeriodo.periodo_id == filtro.periodo_id)
    return consulta


def _sin_creador(filas, sesion: Sesion) -> list[dict[str, Any]]:
    """Solo Mesa ve quién registró cada movimiento."""
    resultado = [dict(f) for f in filas]
    if not es_mesa(sesion):
        for fila in resultado:
            fila["creado_por_nombre"] = None
    return resultado


def historial(
    session: Session,
    sesion: Sesion,
    integrante_id: int,
    *,
    periodo: Periodo | None,
    pagina: int,
    por_pagina: int,
) -> dict[str, Any]:
    verificar_visible(session, sesion, integrante_id)
    consulta = _consulta_movimientos(
        FiltroMovimientos(
            integrante_id=integrante_id, periodo_id=periodo.id if periodo else None
        )
    )
    total = session.scalar(select(func.count()).select_from(consulta.subquery()))
    filas = session.execute(
        consulta.order_by(MovimientoPuntos.creado_en.desc(), MovimientoPuntos.id.desc())
        .limit(por_pagina)
        .offset((pagina - 1) * por_pagina)
    ).mappings()
    return {
        "total": total,
        "pagina": pagina,
        "por_pagina": por_pagina,
        "elementos": _sin_creador(filas, sesion),
    }


def movimientos_por(session: Session, sesion: Sesion, **filtro: Any) -> list[dict[str, Any]]:
    filas = session.execute(
        _consulta_movimientos(FiltroMovimientos(**filtro)).order_by(MovimientoPuntos.id)
    ).mappings()
    return _sin_creador(filas, sesion)
