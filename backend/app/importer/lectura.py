"""Lectura del archivo con Polars: encabezados, espacios y renglones vacíos.

Todo se lee como texto para no perder decimales. Pydantic convierte los tipos después.
"""

import io
import unicodedata

import polars as pl

from app.importer.errores import ArchivoInvalidoError

TAMANO_MAXIMO = 5 * 1024 * 1024

# Columnas de la plantilla (docs/formato_carga.md).
COLUMNAS = (
    "id",
    "periodo",
    "fila_origen",
    "nombre",
    "comunidad",
    "microproyecto",
    "rol",
    "puntos_pendientes_inicio",
    "puntos_acumulados",
    "puntos_pendientes",
    "brigadas_simples",
    "brigadas_dobles",
    "eventos_recaudacion",
    "ausencias_eventos",
    "ausencias_simples",
    "ausencias_dobles",
    "dias_fase_contacto",
)
OBLIGATORIAS = (
    "nombre",
    "comunidad",
    "microproyecto",
    "puntos_pendientes_inicio",
    "puntos_acumulados",
    "puntos_pendientes",
)

# Encabezados de la hoja que usa Mesa (sin acentos y en minúsculas).
ALIAS = {
    "#": "fila_origen",
    "mp": "microproyecto",
    "debes": "puntos_pendientes",
    "brigadas realizadas": "puntos_acumulados",
    "brigadas simples": "brigadas_simples",
    "brigadas dobles": "brigadas_dobles",
    "eventos de recaudacion": "eventos_recaudacion",
    "ausencias a eventos de recaudacion": "ausencias_eventos",
    "ausencias a brigadas simples": "ausencias_simples",
    "ausencias a brigadas dobles": "ausencias_dobles",
    "fase de contacto": "dias_fase_contacto",
}
# "Brigadas pendientes (inicio Primavera 2026)" cambia de texto cada semestre.
PREFIJOS = {"brigadas pendientes": "puntos_pendientes_inicio"}


def _clave(texto: str) -> str:
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return " ".join(sin_acentos.casefold().split())


def columna_canonica(encabezado: str) -> str | None:
    clave = _clave(encabezado)
    if clave in COLUMNAS:
        return clave
    if clave in ALIAS:
        return ALIAS[clave]
    for prefijo, columna in PREFIJOS.items():
        if clave.startswith(prefijo):
            return columna
    return None


def _leer_tabla(datos: bytes) -> pl.DataFrame:
    if not datos:
        raise ArchivoInvalidoError(["El archivo está vacío"])
    if len(datos) > TAMANO_MAXIMO:
        raise ArchivoInvalidoError(["El archivo pesa más de 5 MB"])
    try:
        if datos.startswith(b"PK"):
            # .xlsx o .xlsm: solo se lee la primera hoja y nunca se ejecutan macros.
            # Se conservan renglones vacíos para que `fila` coincida con la hoja.
            return pl.read_excel(
                io.BytesIO(datos),
                engine="calamine",
                infer_schema_length=0,
                drop_empty_rows=False,
                drop_empty_cols=False,
                raise_if_empty=False,
            )
        return pl.read_csv(
            io.BytesIO(datos.removeprefix(b"\xef\xbb\xbf")),
            infer_schema=False,
            raise_if_empty=False,
        )
    except Exception as exc:  # Polars lanza varios tipos según el formato.
        raise ArchivoInvalidoError([f"No se pudo leer el archivo: {exc}"]) from exc


def leer(datos: bytes) -> pl.DataFrame:
    """Devuelve las columnas de la plantilla como texto, más `fila` (renglón de la hoja)."""
    tabla = _leer_tabla(datos)
    errores: list[str] = []
    nombres: dict[str, str] = {}
    for encabezado in tabla.columns:
        if encabezado.startswith("__UNNAMED__") or not encabezado.strip():
            if tabla[encabezado].drop_nulls().str.strip_chars().str.len_chars().sum():
                errores.append("Hay datos en una columna sin encabezado")
            tabla = tabla.drop(encabezado)
            continue
        columna = columna_canonica(encabezado)
        if columna is None:
            errores.append(f"Columna desconocida: «{encabezado.strip()}»")
        elif columna in nombres.values():
            errores.append(f"La columna {columna} aparece dos veces")
        else:
            nombres[encabezado] = columna
    faltantes = [c for c in OBLIGATORIAS if c not in nombres.values()]
    if faltantes:
        errores.append(f"Faltan columnas: {', '.join(faltantes)}")
    if errores:
        raise ArchivoInvalidoError(errores)

    tabla = tabla.rename(nombres).with_row_index("fila", offset=2)
    texto = [c for c in tabla.columns if c != "fila"]
    limpio = pl.col(texto).str.replace_all(r"\s+", " ").str.strip_chars()
    tabla = tabla.with_columns(pl.when(limpio != "").then(limpio))
    tabla = tabla.filter(~pl.all_horizontal(pl.col(texto).is_null()))
    if tabla.is_empty():
        raise ArchivoInvalidoError(["El archivo no tiene datos"])
    return tabla.with_columns(pl.col("fila").cast(pl.Int64))
