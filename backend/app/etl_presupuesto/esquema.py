"""Validación de cada renglón con Pydantic v2. Los catálogos se resuelven en carga.py.

Vacío significa desconocido: los campos que lo admiten quedan en None, nunca en 0.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from app.etl_presupuesto.lectura import Renglon
from app.models.enums import Periodicidad, TipoBrigada, TipoFondo

CENTAVO = Decimal("0.01")
LIMITE = Decimal("999999999999.99")  # NUMERIC(14,2)
PLAZAS_VALIDAS = (13, 16)  # Capacidad habitual y alternativa de las camionetas.
_FECHA = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:[ T]00:00:00(?:\.0+)?)?$")
_VERDADERO = {"true", "verdadero", "si", "sí", "1"}
_FALSO = {"false", "falso", "no", "0"}


def _numero(valor: Any, decimales: int = 2) -> Decimal:
    try:
        numero = Decimal(str(valor).replace(",", ""))
    except InvalidOperation:
        raise ValueError(f"«{valor}» no es un número") from None
    if not numero.is_finite():
        raise ValueError(f"«{valor}» no es un número")
    paso = Decimal(1).scaleb(-decimales)
    redondeado = numero.quantize(paso)
    # Excel guarda a veces 1234.5600000000001 en lugar de 1234.56.
    if abs(numero - redondeado) > Decimal("0.000001"):
        raise ValueError(f"«{valor}» tiene más de {decimales} decimales")
    if abs(redondeado) > LIMITE:
        raise ValueError(f"«{valor}» es demasiado grande")
    return redondeado


def _dinero(valor: Any) -> Decimal:
    if valor is None:
        raise ValueError("no puede ir vacío")
    numero = _numero(valor)
    if numero < 0:
        raise ValueError("no puede ser negativo")
    return numero


def _dinero_opcional(valor: Any) -> Decimal | None:
    """Saldos: pueden ser negativos y, si están vacíos, son desconocidos."""
    return None if valor is None else _numero(valor)


def _entero(valor: Any) -> int:
    if valor is None:
        raise ValueError("no puede ir vacío")
    numero = _numero(valor)
    if numero != numero.to_integral_value():
        raise ValueError(f"«{valor}» debe ser un número entero")
    return int(numero)


def _fecha(valor: Any) -> date | None:
    if valor is None:
        return None
    coincide = _FECHA.match(str(valor))
    if not coincide:
        raise ValueError(f"«{valor}» no es una fecha (AAAA-MM-DD, sin hora)")
    try:
        return date.fromisoformat(coincide.group(1))
    except ValueError:
        raise ValueError(f"«{valor}» no es una fecha válida") from None


def _booleano(valor: Any) -> bool:
    texto = str(valor).strip().casefold() if valor is not None else ""
    if texto in _VERDADERO:
        return True
    if texto in _FALSO:
        return False
    raise ValueError(f"«{valor}» debe ser verdadero o falso")


def _mayusculas(valor: Any) -> Any:
    return valor.upper() if isinstance(valor, str) else valor


Dinero = Annotated[Decimal, BeforeValidator(_dinero)]
DineroOpcional = Annotated[Decimal | None, BeforeValidator(_dinero_opcional)]
Entero = Annotated[int, BeforeValidator(_entero)]
Fecha = Annotated[date, BeforeValidator(_fecha)]
FechaOpcional = Annotated[date | None, BeforeValidator(_fecha)]
Booleano = Annotated[bool, BeforeValidator(_booleano)]
Texto = Annotated[str, Field(min_length=1, max_length=200)]


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    fila: int = Field(gt=1)
    periodo: Texto
    fuente: str | None = Field(default=None, max_length=500)


class _ConBrigada(Base):
    comunidad: Texto
    tipo_brigada: Annotated[TipoBrigada, BeforeValidator(_mayusculas)]
    plazas: Entero

    @field_validator("plazas")
    @classmethod
    def _plazas(cls, valor: int) -> int:
        if valor not in PLAZAS_VALIDAS:
            raise ValueError(f"debe ser {' o '.join(map(str, PLAZAS_VALIDAS))}")
        return valor


class Semestre(Base):
    nombre: Texto
    moneda: Annotated[str, BeforeValidator(_mayusculas)]
    cuota_total: Dinero
    num_parcialidades: Entero = Field(ge=1, le=12)
    saldo_inicial_mxn: DineroOpcional = None
    cupo_minimo_demo: Entero = Field(gt=0)
    capacidad_habitual: Entero = Field(gt=0)
    fase_habilitada: Booleano
    naturaleza: str | None = None

    @field_validator("moneda")
    @classmethod
    def _moneda(cls, valor: str) -> str:
        if valor != "MXN":
            raise ValueError("solo se admite MXN")
        return valor


class Tarifa(_ConBrigada):
    costo_unitario_mxn: Dinero = Field(gt=0)
    incluye_iva: Booleano


class Plan(_ConBrigada):
    cantidad_planeada: Entero = Field(ge=0, le=100)


class Vencimiento(Base):
    numero_parcialidad: Entero = Field(ge=1, le=12)
    fecha_limite: Fecha
    monto_mxn: Dinero = Field(gt=0)


class RifaFila(Base):
    codigo_rifa: Annotated[str, BeforeValidator(_mayusculas), Field(pattern=r"^[A-Z0-9_-]{1,10}$")]
    nombre: Texto
    boletos_por_integrante: Entero = Field(gt=0, le=1000)
    precio_boleto_mxn: Dinero = Field(gt=0)
    fecha_anuncio: FechaOpcional = None
    fecha_limite: FechaOpcional = None
    fecha_rifa: FechaOpcional = None

    @model_validator(mode="after")
    def _orden(self) -> "RifaFila":
        fechas = [f for f in (self.fecha_anuncio, self.fecha_limite, self.fecha_rifa) if f]
        if fechas != sorted(fechas):
            raise ValueError("las fechas deben ir en orden: anuncio, límite y rifa")
        return self


class FondoFila(Base):
    comunidad: Texto
    tipo_fondo: Annotated[TipoFondo, BeforeValidator(_mayusculas)]
    microproyecto: Annotated[str | None, BeforeValidator(_mayusculas)] = None
    asignacion_nueva_mxn: Dinero
    saldo_arrastre_mxn: DineroOpcional = None

    @model_validator(mode="after")
    def _microproyecto(self) -> "FondoFila":
        if self.tipo_fondo == TipoFondo.GENERAL and self.microproyecto is not None:
            raise ValueError("un fondo general no lleva microproyecto")
        if self.tipo_fondo == TipoFondo.MICROPROYECTO and self.microproyecto is None:
            raise ValueError("un fondo de microproyecto necesita el microproyecto")
        return self


class GastoOperativo(Base):
    codigo_concepto: Annotated[
        str, BeforeValidator(_mayusculas), Field(pattern=r"^[A-Z0-9_]{1,20}$")
    ]
    concepto: Annotated[str, Field(min_length=1, max_length=120)]
    periodicidad: Annotated[Periodicidad, BeforeValidator(_mayusculas)]
    costo_unitario_mxn: Dinero
    cantidad_semestre: Annotated[Decimal, BeforeValidator(_dinero), Field(gt=0, le=1000)]


MODELOS: dict[str, type[Base]] = {
    "semestres": Semestre,
    "tarifas_transporte": Tarifa,
    "plan_transporte": Plan,
    "vencimientos_cuotas": Vencimiento,
    "rifas": RifaFila,
    "fondos": FondoFila,
    "gastos_operativos": GastoOperativo,
}


def validar(renglon: Renglon) -> tuple[Base | None, list[str]]:
    """Devuelve el renglón validado o los errores con hoja, fila y campo."""
    modelo = MODELOS[renglon.hoja]
    try:
        return modelo.model_validate({"fila": renglon.fila, **renglon.valores}), []
    except ValidationError as exc:
        errores = []
        for error in exc.errors():
            campo = ".".join(str(p) for p in error["loc"]) or "renglón"
            mensaje = error["msg"].removeprefix("Value error, ")
            errores.append(f"{renglon.hoja}, fila {renglon.fila}, {campo}: {mensaje}")
        return None, errores
