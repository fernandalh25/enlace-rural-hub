"""Validación de cada renglón con Pydantic v2. El cruce con la base va en carga.py.

En el archivo conciliado una celda de pago vacía significa que no hubo pago (0).
"""

from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, model_validator

from app.etl_presupuesto.esquema import Dinero, DineroOpcional, Entero, _dinero, _mayusculas
from app.etl_cuotas.lectura import Renglon

# El ajuste de liquidación es un redondeo; uno mayor lo decide Mesa con un ajuste manual.
AJUSTE_MAXIMO = Decimal("1.00")


def _cero_si_vacio(valor: Any) -> Decimal:
    return Decimal("0.00") if valor is None else _dinero(valor)


DineroCero = Annotated[Decimal, BeforeValidator(_cero_si_vacio)]
Texto = Annotated[str, Field(min_length=1, max_length=200)]
TextoOpcional = Annotated[str | None, Field(default=None, max_length=500)]
Mayusculas = BeforeValidator(_mayusculas)


class _Base(BaseModel):
    # Las columnas de conciliación (nombre_en_pagos, etc.) se leen pero no se cargan.
    model_config = ConfigDict(extra="ignore", frozen=True)

    fila: int = Field(gt=1)
    periodo: Texto


class FilaCuota(_Base):
    fila_padron: Entero = Field(gt=0)
    nombre: Texto
    comunidad: Texto
    microproyecto: Annotated[Texto, Mayusculas]
    rol: Annotated[Texto, Mayusculas]
    tipo_cuota: Annotated[Literal["ORDINARIA", "ULTIMA_BRIGADA", "CUOTA_CERO"], Mayusculas]
    cuota_asignada: Dinero
    pago_1: DineroCero
    pago_2: DineroCero
    pago_3: DineroCero
    pago_4: DineroCero
    total_pagado: Dinero
    ajuste_liquidacion: DineroCero
    deuda_pendiente: Dinero
    saldo_a_favor: DineroCero
    estado: Annotated[Literal["LIQUIDADO", "PARCIAL", "SIN_PAGO", "CUOTA_CERO"], Mayusculas]

    @property
    def pagos(self) -> list[tuple[int, Decimal]]:
        """(número de columna, monto) de cada pago distinto de cero."""
        montos = (self.pago_1, self.pago_2, self.pago_3, self.pago_4)
        return [(n, m) for n, m in enumerate(montos, start=1) if m > 0]

    @model_validator(mode="after")
    def _cuadra(self) -> "FilaCuota":
        if self.ajuste_liquidacion > AJUSTE_MAXIMO:
            raise ValueError(
                f"el ajuste de liquidación pasa de ${AJUSTE_MAXIMO}; hazlo como ajuste manual"
            )
        if sum((m for _, m in self.pagos), Decimal(0)) != self.total_pagado:
            raise ValueError("los pagos no suman total_pagado")
        neto = self.cuota_asignada - self.total_pagado - self.ajuste_liquidacion
        if neto != self.deuda_pendiente - self.saldo_a_favor:
            raise ValueError(
                "cuota − pagado − ajuste no es igual a deuda pendiente − saldo a favor"
            )
        if self.deuda_pendiente > 0 and self.saldo_a_favor > 0:
            raise ValueError("no puede tener deuda y saldo a favor a la vez")
        if (self.tipo_cuota == "CUOTA_CERO") != (self.cuota_asignada == 0):
            raise ValueError("solo la cuota CUOTA_CERO es de $0")
        esperado = (
            "CUOTA_CERO" if self.cuota_asignada == 0
            else "LIQUIDADO" if self.deuda_pendiente == 0
            else "SIN_PAGO" if self.total_pagado == 0
            else "PARCIAL"
        )  # fmt: skip
        if self.estado != esperado:
            raise ValueError(f"el estado debería ser {esperado}, no {self.estado}")
        return self


class FilaSaldoHistorico(_Base):
    nombre: Texto
    comunidad: Texto | None = None
    microproyecto: Annotated[Texto | None, Mayusculas] = None
    cuota_original: DineroOpcional = None
    pagado_original: DineroOpcional = None
    saldo_a_favor: Dinero
    fila_origen_pagos: Entero | None = None
    situacion: Annotated[str | None, Field(default=None, max_length=40)] = None
    nota: TextoOpcional = None

    @model_validator(mode="after")
    def _positivo(self) -> "FilaSaldoHistorico":
        if self.saldo_a_favor <= 0:
            raise ValueError("el saldo a favor debe ser mayor que cero")
        return self


class FilaExcluido(_Base):
    fila_padron: Entero = Field(gt=0)
    nombre: Texto
    comunidad: Texto
    microproyecto: Annotated[Texto, Mayusculas]
    motivo: TextoOpcional = None
    accion: TextoOpcional = None


MODELOS: dict[str, type[_Base]] = {
    "saldos_cuotas": FilaCuota,
    "saldo_historico": FilaSaldoHistorico,
    "excluidos_demo": FilaExcluido,
}


def validar(renglon: Renglon) -> tuple[_Base | None, list[str]]:
    """Devuelve el renglón validado o los errores, con hoja, fila y campo (sin nombres)."""
    try:
        return MODELOS[renglon.hoja].model_validate({"fila": renglon.fila, **renglon.valores}), []
    except ValidationError as exc:
        errores = []
        for error in exc.errors():
            campo = ".".join(str(p) for p in error["loc"]) or "renglón"
            mensaje = error["msg"].removeprefix("Value error, ")
            errores.append(f"{renglon.hoja}, fila {renglon.fila}, {campo}: {mensaje}")
        return None, errores
