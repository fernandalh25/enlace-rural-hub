"""Pruebas del importador. Todos los nombres y cifras son ficticios."""

import io
from decimal import Decimal

import openpyxl
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.importer.carga import aplicar, registrar_fallida, revisar
from app.importer.esquema import validar
from app.importer.lectura import columna_canonica
from app.models import (
    CorteImportado,
    Importacion,
    Integrante,
    IntegranteMicroproyecto,
    IntegranteRol,
    Microproyecto,
    Rol,
    saldos_puntos,
)

ORIGINAL = [
    "#", "Nombre", "MP", "Comunidad", "Brigadas pendientes\n(inicio Otoño 2030)", "Debes",
    "Brigadas realizadas", "Brigadas simples", "Brigadas dobles", "Eventos de recaudación",
    "Ausencias a eventos de recaudación", "Ausencias a brigadas simples",
    "Ausencias a brigadas dobles", "Fase de contacto",
]  # fmt: skip
PLANTILLA = [
    "id", "periodo", "fila_origen", "nombre", "comunidad", "microproyecto", "rol",
    "puntos_pendientes_inicio", "puntos_acumulados", "puntos_pendientes", "brigadas_simples",
    "brigadas_dobles", "eventos_recaudacion", "ausencias_eventos", "ausencias_simples",
    "ausencias_dobles", "dias_fase_contacto",
]  # fmt: skip


def _xlsx(filas: list[list]) -> bytes:
    libro = openpyxl.Workbook()
    for fila in filas:
        libro.active.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _plantilla(*filas: list) -> bytes:
    return _xlsx([PLANTILLA, *filas])


# 2 simples (1.4) + 1 doble (1.3) + 2 recaudaciones (0.4) + 4 días (3) = 6.1
BASE = [None, "O26", 1, "Persona Ficticia Alfa", "saucillo", "pdc ", None,
        16, 6.1, 9.9, 2, 1, 2, 0, 0, 0, 4]  # fmt: skip


def _fila(**cambios) -> list:
    fila = list(BASE)
    for columna, valor in cambios.items():
        fila[PLANTILLA.index(columna)] = valor
    return fila


def test_alias_de_la_hoja_original():
    assert columna_canonica("Brigadas pendientes\n(inicio Primavera 2027)") == (
        "puntos_pendientes_inicio"
    )
    assert columna_canonica(" MP ") == "microproyecto"
    assert columna_canonica("Eventos de recaudacion") == "eventos_recaudacion"
    assert columna_canonica("Notas") is None


def test_lee_el_formato_original(session: Session):
    datos = _xlsx(
        [
            ORIGINAL,
            [7, "Persona Ficticia Beta", "FAP ", "Plomosas", 16, 9.9, 6.1, 2, 1, 2, 0, 0, 0, 4],
            [None] * 14,
            [8, "Persona Ficticia Gama", "DIA", "Huehuetlilla", 11, 11, 0, 0, 0, 0, 0, 0, 0, 0],
        ]
    )
    revision = revisar(session, datos)
    assert revision.errores == []
    assert revision.filas_leidas == 2
    beta = revision.filas[0]
    assert (beta.fila, beta.fila_origen, beta.microproyecto) == (2, 7, "FAP")
    assert beta.rol == "VOLUNTARIADO"
    assert beta.puntos_pendientes == Decimal("9.9")
    assert revision.filas[1].fila == 4


def test_lee_csv_con_bom(session: Session):
    texto = ",".join(PLANTILLA) + "\n" + ",".join("" if v is None else str(v) for v in BASE)
    revision = revisar(session, b"\xef\xbb\xbf" + texto.encode())
    assert revision.errores == []
    assert revision.filas[0].comunidad == "Saucillo"


def test_errores_de_formato_sin_nombres(session: Session):
    datos = _plantilla(
        _fila(puntos_pendientes="abc"),
        _fila(fila_origen=2, nombre="Persona Ficticia Delta", brigadas_simples=1.5),
        _fila(fila_origen=3, nombre="Persona Ficticia Eta", rol="Jefa"),
        _fila(fila_origen=4, nombre=None),
        _fila(fila_origen=5, nombre="Persona Ficticia Iota", id=99),
    )
    revision = revisar(session, datos)
    texto = "\n".join(revision.errores)
    assert "fila 2 (#1), puntos_pendientes: «abc» no es un número" in texto
    assert "fila 3 (#2), brigadas_simples: «1.5» debe ser un número entero" in texto
    assert "fila 4 (#3), rol: rol desconocido" in texto
    assert "fila 5 (#4), nombre: no puede ir vacío" in texto
    assert "fila 6 (#5), id: por ahora debe ir vacía" in texto
    assert "Ficticia" not in texto
    assert not revision.valida


def test_columnas_desconocidas_o_faltantes(session: Session):
    revision = revisar(session, _xlsx([["nombre", "comunidad", "Notas"], ["A B", "Saucillo"]]))
    assert "Columna desconocida: «Notas»" in revision.errores
    assert any(e.startswith("Faltan columnas: microproyecto") for e in revision.errores)
    assert revisar(session, b"").errores == ["El archivo está vacío"]


def test_catalogos_y_duplicados(session: Session):
    datos = _plantilla(
        _fila(comunidad="Atlantis"),
        _fila(fila_origen=2, nombre="Persona Ficticia Beta", microproyecto="XYZ"),
        _fila(fila_origen=3, nombre="persona  ficticia ALFA"),
        _fila(fila_origen=3, nombre="Persona Ficticia Gama", periodo="P26"),
    )
    texto = "\n".join(revisar(session, datos).errores)
    assert "fila 2 (#1): comunidad desconocida «Atlantis»" in texto
    assert "fila 3 (#2): microproyecto desconocido «XYZ»" in texto
    assert "Nombre repetido en: fila 2 (#1), fila 4 (#3)" in texto
    assert "El número #3 se repite en: fila 4 (#3), fila 5 (#3)" in texto
    assert "fila 5 (#3): el periodo P26 no es el abierto (O26)" in texto


def test_advertencias(session: Session):
    datos = _plantilla(
        _fila(),
        _fila(fila_origen=2, nombre="Gama", puntos_acumulados=6.4, puntos_pendientes=9.6),
        _fila(fila_origen=3, nombre="Persona Ficticia Delta", puntos_pendientes=5,
              dias_fase_contacto=10, puntos_acumulados=10.6),
    )  # fmt: skip
    revision = revisar(session, datos)
    assert revision.errores == []
    texto = "\n".join(revision.advertencias)
    assert "fila 3 (#2): los conteos suman 6.1 puntos y el archivo dice 6.4" in texto
    assert "fila 3 (#2): el nombre tiene una sola palabra" in texto
    assert "fila 4 (#3): pendientes al inicio − acumulados − pendientes = +0.40" in texto
    assert "fila 4 (#3): 10 días de fase de contacto; el máximo anual es 8" in texto
    assert len(revision.advertencias) == 4


def test_decimales_de_excel():
    fila, errores = validar(
        {"fila": 2, "nombre": "A B", "comunidad": "Saucillo", "microproyecto": "DIA",
         "puntos_pendientes_inicio": "16", "puntos_acumulados": "0.30000000000000004",
         "puntos_pendientes": "15.7"}
    )  # fmt: skip
    assert errores == []
    assert fila.puntos_acumulados == Decimal("0.30")
    _, errores = validar(
        {"fila": 2, "nombre": "A B", "comunidad": "Saucillo", "microproyecto": "DIA",
         "puntos_pendientes_inicio": "16", "puntos_acumulados": "0.305",
         "puntos_pendientes": "15.7"}
    )  # fmt: skip
    assert "tiene más de 2 decimales" in errores[0]


def test_aplicar(session: Session):
    datos = _plantilla(
        _fila(rol="mesa"),
        _fila(fila_origen=2, nombre="Persona Ficticia Beta", rol="Coordinador comunidad",
              brigadas_simples=None, puntos_pendientes=-1.25),
    )  # fmt: skip
    revision = revisar(session, datos)
    assert revision.valida, revision.errores
    importacion, altas = aplicar(session, revision, origen="prueba")

    assert importacion.estado == "COMPLETADA"
    assert importacion.commit_sha == "prueba"
    assert "Ficticia" not in str(importacion.reporte)
    assert importacion.reporte["por_rol"] == {"MESA": 1, "COORDINADOR_COMUNIDAD": 1}

    (alfa, alfa_id), (beta, beta_id) = altas
    saldos = dict(
        session.execute(
            select(saldos_puntos.c.integrante_id, saldos_puntos.c.puntos_pendientes).where(
                saldos_puntos.c.integrante_id.in_([alfa_id, beta_id])
            )
        ).all()
    )
    assert saldos == {alfa_id: Decimal("9.9"), beta_id: Decimal("-1.25")}

    rol = session.scalar(
        select(Rol.codigo)
        .join(IntegranteRol, IntegranteRol.rol_id == Rol.id)
        .where(IntegranteRol.integrante_id == beta_id, IntegranteRol.hasta.is_(None))
    )
    assert rol == "COORDINADOR_COMUNIDAD"
    microproyecto = session.scalar(
        select(Microproyecto.codigo)
        .join(IntegranteMicroproyecto)
        .where(IntegranteMicroproyecto.integrante_id == alfa_id)
    )
    assert microproyecto == "PDC"
    assert session.get(Integrante, alfa_id).nombre == "Persona Ficticia Alfa"

    corte = session.scalars(
        select(CorteImportado).where(CorteImportado.importacion_id == importacion.id)
        .order_by(CorteImportado.fila_origen)
    ).all()  # fmt: skip
    assert [c.fila_origen for c in corte] == [1, 2]
    assert corte[1].simples is None and corte[1].dias_fase == 4

    # Una segunda carga del mismo periodo se rechaza, y también los nombres repetidos.
    otra = revisar(session, datos)
    assert "O26 ya tiene una importación completada" in otra.errores
    assert "fila 2 (#1): ya hay una persona con ese nombre en la base" in otra.errores


def test_no_aplica_con_errores_y_registra_fallida(session: Session):
    revision = revisar(session, _plantilla(_fila(comunidad="Atlantis")))
    with pytest.raises(ValueError):
        aplicar(session, revision, origen="prueba")
    registrar_fallida(session, revision, origen="prueba", motivo="La revisión encontró errores")
    fallida = session.scalars(
        select(Importacion).where(Importacion.estado == "FALLIDA")
    ).one()
    assert fallida.reporte["motivo"] == "La revisión encontró errores"
    assert session.scalar(select(Integrante.id).where(Integrante.nombre.like("%Alfa"))) is None
