"""Extracción con Polars: hojas, columnas y renglones del archivo de presupuesto.

Todo se lee como texto (esquema explícito, sin inferir tipos) para no perder decimales
ni convertir vacíos en cero. Pydantic convierte los tipos después (esquema.py).
"""

import io
import unicodedata
from dataclasses import dataclass

import polars as pl

from app.etl_presupuesto.errores import ArchivoInvalidoError

TAMANO_MAXIMO = 5 * 1024 * 1024

# Contrato de entrada (docs/presupuesto/formato_carga.md): hoja -> columnas, en orden.
HOJAS: dict[str, tuple[str, ...]] = {
    "semestres": (
        "periodo", "nombre", "moneda", "cuota_total", "num_parcialidades",
        "saldo_inicial_mxn", "cupo_minimo_demo", "capacidad_habitual",
        "fase_habilitada", "naturaleza", "fuente",
    ),
    "tarifas_transporte": (
        "periodo", "comunidad", "tipo_brigada", "plazas", "costo_unitario_mxn",
        "incluye_iva", "fuente",
    ),
    "plan_transporte": (
        "periodo", "comunidad", "tipo_brigada", "plazas", "cantidad_planeada", "fuente",
    ),
    "vencimientos_cuotas": (
        "periodo", "numero_parcialidad", "fecha_limite", "monto_mxn", "fuente",
    ),
    "rifas": (
        "periodo", "codigo_rifa", "nombre", "boletos_por_integrante", "precio_boleto_mxn",
        "fecha_anuncio", "fecha_limite", "fecha_rifa", "fuente",
    ),
    "fondos": (
        "periodo", "comunidad", "tipo_fondo", "microproyecto", "asignacion_nueva_mxn",
        "saldo_arrastre_mxn", "fuente",
    ),
    "gastos_operativos": (
        "periodo", "codigo_concepto", "concepto", "periodicidad", "costo_unitario_mxn",
        "cantidad_semestre", "fuente",
    ),
}  # fmt: skip

# Hojas de referencia histórica: se reconocen y nunca se cargan.
PREFIJO_REFERENCIA = "ref_"


@dataclass(frozen=True)
class Renglon:
    hoja: str
    fila: int  # Renglón de la hoja (el encabezado es el 1).
    valores: dict[str, str | None]


@dataclass
class Extraccion:
    renglones: dict[str, list[Renglon]]
    ignoradas: list[str]


def clave(texto: str) -> str:
    """Minúsculas, sin acentos y con espacios simples: para comparar nombres."""
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return " ".join(sin_acentos.casefold().split())


def _leer_hoja(datos: bytes, hoja: str) -> pl.DataFrame:
    return pl.read_excel(
        io.BytesIO(datos),
        sheet_name=hoja,
        engine="calamine",
        # Esquema explícito: toda columna es texto. Nunca se infieren tipos.
        infer_schema_length=0,
        drop_empty_rows=False,
        drop_empty_cols=False,
        raise_if_empty=False,
    )


def leer(
    datos: bytes,
    hojas: dict[str, tuple[str, ...]] = HOJAS,
    prefijo_referencia: str | None = PREFIJO_REFERENCIA,
) -> Extraccion:
    """Lee las hojas del contrato `hojas`. También la usa el ETL de cuotas (app.etl_cuotas)."""
    if not datos:
        raise ArchivoInvalidoError(["El archivo está vacío"])
    if len(datos) > TAMANO_MAXIMO:
        raise ArchivoInvalidoError(["El archivo pesa más de 5 MB"])
    if not datos.startswith(b"PK"):
        raise ArchivoInvalidoError(["El archivo debe ser .xlsx"])
    try:
        nombres = list(
            pl.read_excel(
                io.BytesIO(datos), sheet_id=0, engine="calamine", infer_schema_length=0
            ).keys()
        )
    except Exception as exc:  # Polars lanza varios tipos según el problema.
        raise ArchivoInvalidoError([f"No se pudo leer el archivo: {exc}"]) from exc

    errores: list[str] = []
    ignoradas = [n for n in nombres if prefijo_referencia and n.startswith(prefijo_referencia)]
    for nombre in nombres:
        if nombre not in hojas and nombre not in ignoradas:
            errores.append(f"Hoja inesperada: «{nombre}»")
    for nombre in hojas:
        if nombre not in nombres:
            errores.append(f"Falta la hoja «{nombre}»")
    if errores:
        raise ArchivoInvalidoError(errores)

    renglones: dict[str, list[Renglon]] = {}
    for hoja, columnas in hojas.items():
        try:
            tabla = _leer_hoja(datos, hoja)
        except Exception as exc:
            raise ArchivoInvalidoError([f"{hoja}: no se pudo leer ({exc})"]) from exc
        encabezados = [c.strip() for c in tabla.columns]
        sin_nombre = [c for c in encabezados if not c or c.startswith("__UNNAMED__")]
        if sin_nombre:
            errores.append(f"{hoja}: hay columnas sin encabezado")
        faltan = [c for c in columnas if c not in encabezados]
        sobran = [c for c in encabezados if c not in columnas and c not in sin_nombre]
        if faltan:
            errores.append(f"{hoja}: faltan columnas: {', '.join(faltan)}")
        if sobran:
            errores.append(f"{hoja}: columnas inesperadas: {', '.join(sobran)}")
        if len(set(encabezados)) != len(encabezados):
            errores.append(f"{hoja}: hay columnas repetidas")
        if faltan or sobran or sin_nombre:
            continue

        tabla = tabla.rename(dict(zip(tabla.columns, encabezados, strict=True)))
        limpio = pl.col(list(columnas)).str.replace_all(r"\s+", " ").str.strip_chars()
        tabla = tabla.select(pl.when(limpio != "").then(limpio).name.keep())
        filas = []
        for indice, valores in enumerate(tabla.iter_rows(named=True), start=2):
            if any(v is not None for v in valores.values()):
                filas.append(Renglon(hoja, indice, valores))
        renglones[hoja] = filas

    if errores:
        raise ArchivoInvalidoError(errores)
    return Extraccion(renglones=renglones, ignoradas=ignoradas)
