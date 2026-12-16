"""Revisión contra la base y alta de las personas del archivo.

`revisar` no escribe nada. `aplicar` escribe todo en la transacción de la sesión;
quien llama decide si hace commit. Los mensajes y el reporte no llevan nombres:
se refieren a cada persona por su renglón de la hoja.
"""

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.importer.errores import ArchivoInvalidoError
from app.importer.esquema import FilaCarga, validar
from app.importer.lectura import leer
from app.models import (
    Comunidad,
    CorteImportado,
    Importacion,
    Integrante,
    IntegranteMicroproyecto,
    IntegrantePeriodo,
    IntegranteRol,
    Microproyecto,
    Periodo,
    ReglaPuntuacion,
    Rol,
    TipoMovimiento,
)
from app.models.enums import EstadoPeriodo, OrigenSaldo, TipoImportacion
from app.services.auditoria import registrar_auditoria
from app.services.integrantes import normalizar_nombre
from app.services.periodos import bloquear_periodo


@dataclass
class Revision:
    checksum: str
    filas_leidas: int = 0
    filas: list[FilaCarga] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    periodo_id: int | None = None
    periodo_codigo: str | None = None

    @property
    def valida(self) -> bool:
        return not self.errores and bool(self.filas)

    def reporte(self) -> dict[str, Any]:
        """Lo que se guarda en importaciones.reporte. No contiene nombres."""
        return {
            "periodo": self.periodo_codigo,
            "filas_leidas": self.filas_leidas,
            "filas_validas": len(self.filas),
            "por_comunidad": dict(Counter(f.comunidad for f in self.filas)),
            "por_microproyecto": dict(Counter(f.microproyecto for f in self.filas)),
            "por_rol": dict(Counter(f.rol.value for f in self.filas)),
            "puntos_pendientes_total": str(
                sum((f.puntos_pendientes for f in self.filas), Decimal(0))
            ),
            "errores": self.errores,
            "advertencias": self.advertencias,
        }


def _periodo_abierto(session: Session) -> Periodo | None:
    return session.scalar(select(Periodo).where(Periodo.estado == EstadoPeriodo.ABIERTO))


def _pesos(session: Session, periodo_id: int) -> dict[str, tuple[Decimal, Decimal | None]]:
    filas = session.execute(
        select(
            TipoMovimiento.codigo,
            ReglaPuntuacion.puntos_por_unidad,
            ReglaPuntuacion.cantidad_maxima,
        )
        .join(ReglaPuntuacion, ReglaPuntuacion.tipo_id == TipoMovimiento.id)
        .where(ReglaPuntuacion.periodo_id == periodo_id)
    ).all()
    return {codigo: (peso, maximo) for codigo, peso, maximo in filas}


def _comparar_con_base(session: Session, revision: Revision) -> None:
    periodo = _periodo_abierto(session)
    if periodo is None:
        revision.errores.append("No hay un periodo abierto")
        return
    revision.periodo_id, revision.periodo_codigo = periodo.id, periodo.codigo

    completada = session.scalar(
        select(Importacion.id).where(
            Importacion.periodo_id == periodo.id,
            Importacion.estado == "COMPLETADA",
            Importacion.tipo == TipoImportacion.PUNTOS,
        )
    )
    if completada is not None:
        revision.errores.append(f"{periodo.codigo} ya tiene una importación completada")

    comunidades = {normalizar_nombre(n): n for n in session.scalars(select(Comunidad.nombre))}
    microproyectos = set(session.scalars(select(Microproyecto.codigo)))
    existentes = set(session.scalars(select(Integrante.nombre_normalizado)))
    pesos = _pesos(session, periodo.id)
    limite_fase = pesos.get("FASE_CONTACTO", (None, None))[1]

    validas = []
    for fila in revision.filas:
        errores = []
        if fila.periodo is not None and fila.periodo != periodo.codigo:
            errores.append(f"el periodo {fila.periodo} no es el abierto ({periodo.codigo})")
        comunidad = comunidades.get(normalizar_nombre(fila.comunidad))
        if comunidad is None:
            errores.append(f"comunidad desconocida «{fila.comunidad}»")
        if fila.microproyecto not in microproyectos:
            errores.append(f"microproyecto desconocido «{fila.microproyecto}»")
        if normalizar_nombre(fila.nombre) in existentes:
            errores.append("ya hay una persona con ese nombre en la base")
        if errores:
            revision.errores.extend(f"{fila.referencia}: {e}" for e in errores)
            continue
        validas.append(fila.model_copy(update={"comunidad": comunidad}))

        diferencia = fila.puntos_pendientes_inicio - fila.puntos_acumulados - fila.puntos_pendientes
        if diferencia:
            revision.advertencias.append(
                f"{fila.referencia}: pendientes al inicio − acumulados − pendientes = {diferencia:+}"
                " (se usa la columna de puntos pendientes)"
            )
        conteos = fila.conteos()
        if all(v is not None for v in conteos.values()) and set(conteos) <= set(pesos):
            calculado = sum((pesos[t][0] * n for t, n in conteos.items()), Decimal(0))
            if calculado != fila.puntos_acumulados:
                revision.advertencias.append(
                    f"{fila.referencia}: los conteos suman {calculado.normalize():f} puntos y el"
                    f" archivo dice {fila.puntos_acumulados.normalize():f}"
                    f" (diferencia {fila.puntos_acumulados - calculado:+})"
                )
        dias = fila.dias_fase_contacto
        if limite_fase is not None and dias is not None and dias > limite_fase:
            revision.advertencias.append(
                f"{fila.referencia}: {dias} días de fase de contacto; el máximo anual es"
                f" {limite_fase.normalize():f}"
            )
        if len(fila.nombre.split()) < 2:
            revision.advertencias.append(f"{fila.referencia}: el nombre tiene una sola palabra")
    revision.filas = validas


def _duplicados(revision: Revision) -> None:
    por_nombre: dict[str, list[str]] = defaultdict(list)
    por_origen: dict[int, list[str]] = defaultdict(list)
    for fila in revision.filas:
        por_nombre[normalizar_nombre(fila.nombre)].append(fila.referencia)
        if fila.fila_origen is not None:
            por_origen[fila.fila_origen].append(fila.referencia)
    for referencias in por_nombre.values():
        if len(referencias) > 1:
            revision.errores.append(f"Nombre repetido en: {', '.join(referencias)}")
    for numero, referencias in por_origen.items():
        if len(referencias) > 1:
            revision.errores.append(f"El número #{numero} se repite en: {', '.join(referencias)}")


def revisar(session: Session, datos: bytes) -> Revision:
    revision = Revision(checksum=hashlib.sha256(datos).hexdigest())
    try:
        tabla = leer(datos)
    except ArchivoInvalidoError as exc:
        revision.errores.extend(exc.errores)
        return revision

    revision.filas_leidas = tabla.height
    for renglon in tabla.iter_rows(named=True):
        fila, errores = validar(renglon)
        revision.errores.extend(errores)
        if fila is not None:
            revision.filas.append(fila)
    _duplicados(revision)
    _comparar_con_base(session, revision)
    return revision


def aplicar(
    session: Session, revision: Revision, *, origen: str, fecha: date | None = None
) -> tuple[Importacion, list[tuple[FilaCarga, int]]]:
    """Da de alta a cada persona con su rol, microproyecto y saldo inicial."""
    if not revision.valida or revision.periodo_id is None:
        raise ValueError("Solo se aplica una revisión sin errores")
    periodo = bloquear_periodo(session, revision.periodo_id)
    if periodo.estado != EstadoPeriodo.ABIERTO:
        raise ValueError("El periodo ya no está abierto")
    desde = fecha or periodo.fecha_inicio or date.today()
    ahora = datetime.now(UTC)

    comunidades = {n: i for n, i in session.execute(select(Comunidad.nombre, Comunidad.id))}
    microproyectos = {
        c: i for c, i in session.execute(select(Microproyecto.codigo, Microproyecto.id))
    }
    roles = {c: i for c, i in session.execute(select(Rol.codigo, Rol.id))}

    importacion = Importacion(
        periodo_id=periodo.id,
        commit_sha=origen,
        checksum_sha256=revision.checksum,
        estado="COMPLETADA",
        filas_leidas=revision.filas_leidas,
        reporte=revision.reporte(),
    )
    session.add(importacion)
    session.flush()

    altas = []
    for fila in revision.filas:
        integrante = Integrante(
            nombre=fila.nombre,
            nombre_normalizado=normalizar_nombre(fila.nombre),
            comunidad_id=comunidades[fila.comunidad],
        )
        session.add(integrante)
        session.flush()
        inscripcion = IntegrantePeriodo(
            integrante_id=integrante.id,
            periodo_id=periodo.id,
            puntos_iniciales=fila.puntos_pendientes,
            origen=OrigenSaldo.IMPORTACION,
        )
        session.add_all(
            [
                IntegranteRol(integrante_id=integrante.id, rol_id=roles[fila.rol], desde=ahora),
                IntegranteMicroproyecto(
                    integrante_id=integrante.id,
                    microproyecto_id=microproyectos[fila.microproyecto],
                    desde=desde,
                ),
                inscripcion,
            ]
        )
        session.flush()
        session.add(
            CorteImportado(
                integrante_periodo_id=inscripcion.id,
                importacion_id=importacion.id,
                fila_origen=fila.fila_origen or fila.fila,
                inicio_origen=fila.puntos_pendientes_inicio,
                debes_origen=fila.puntos_pendientes,
                realizados_origen=fila.puntos_acumulados,
                simples=fila.brigadas_simples,
                dobles=fila.brigadas_dobles,
                recaudaciones=fila.eventos_recaudacion,
                ausencias_eventos=fila.ausencias_eventos,
                ausencias_simples=fila.ausencias_simples,
                ausencias_dobles=fila.ausencias_dobles,
                dias_fase=fila.dias_fase_contacto,
            )
        )
        registrar_auditoria(
            session,
            usuario_id=None,
            accion="IMPORTAR",
            entidad="integrantes",
            entidad_id=integrante.id,
            despues={
                "importacion_id": importacion.id,
                "fila": fila.fila,
                "rol": fila.rol.value,
                "microproyecto": fila.microproyecto,
                "puntos_iniciales": str(fila.puntos_pendientes),
            },
        )
        altas.append((fila, integrante.id))

    registrar_auditoria(
        session,
        usuario_id=None,
        accion="IMPORTAR",
        entidad="importaciones",
        entidad_id=importacion.id,
        despues={
            "periodo": periodo.codigo,
            "personas": len(altas),
            "checksum_sha256": revision.checksum,
            "origen": origen,
        },
    )
    return importacion, altas


def registrar_fallida(session: Session, revision: Revision, *, origen: str, motivo: str) -> None:
    """Deja constancia de un intento que no se aplicó. No hace commit."""
    if revision.periodo_id is None:
        return
    reporte = revision.reporte() | {"motivo": motivo}
    session.add(
        Importacion(
            periodo_id=revision.periodo_id,
            commit_sha=origen,
            checksum_sha256=revision.checksum,
            estado="FALLIDA",
            filas_leidas=revision.filas_leidas,
            reporte=reporte,
        )
    )
    session.flush()
