"""Contrato de hojas y columnas del archivo de cuotas conciliadas.

La lectura es la misma del ETL de configuración: todo como texto, sin inferir tipos.
"""

from app.etl_presupuesto import lectura as base
from app.etl_presupuesto.lectura import Extraccion, Renglon, clave

HOJAS: dict[str, tuple[str, ...]] = {
    "saldos_cuotas": (
        "periodo", "fila_padron", "nombre", "comunidad", "microproyecto", "rol", "tipo_cuota",
        "cuota_asignada", "pago_1", "pago_2", "pago_3", "pago_4", "total_pagado",
        "ajuste_liquidacion", "deuda_pendiente", "saldo_a_favor", "estado", "nombre_en_pagos",
        "comunidad_en_pagos", "mp_en_pagos", "fila_origen_pagos", "pagado_total_original",
        "deuda_original", "nota_conciliacion",
    ),
    "saldo_historico": (
        "periodo", "nombre", "comunidad", "microproyecto", "cuota_original", "pagado_original",
        "saldo_a_favor", "fila_origen_pagos", "situacion", "nota",
    ),
    "excluidos_demo": (
        "periodo", "fila_padron", "nombre", "comunidad", "microproyecto", "motivo", "accion",
    ),
    "control_importacion": ("Concepto", "Valor / instrucción"),
}  # fmt: skip

# Columnas de pago, en orden: cada una es un pago histórico distinto.
COLUMNAS_PAGO = ("pago_1", "pago_2", "pago_3", "pago_4")


def leer(datos: bytes) -> Extraccion:
    return base.leer(datos, HOJAS, prefijo_referencia=None)


__all__ = ["COLUMNAS_PAGO", "HOJAS", "Extraccion", "Renglon", "clave", "leer"]
