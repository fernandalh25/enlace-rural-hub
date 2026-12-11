"""Validación de cada renglón con Pydantic. Los catálogos se revisan en carga.py."""

from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, field_validator

from app.models.enums import CodigoRol

CENTAVO = Decimal("0.01")
LIMITE = Decimal("99999.99")  # NUMERIC(7,2)


def _decimal(valor: Any) -> Decimal:
    if valor is None:
        raise ValueError("no puede ir vacío")
    try:
        numero = Decimal(str(valor).replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"«{valor}» no es un número") from None
    if not numero.is_finite():
        raise ValueError(f"«{valor}» no es un número")
    redondeado = numero.quantize(CENTAVO)
    # Excel a veces guarda 0.30000000000000004 en lugar de 0.3.
    if abs(numero - redondeado) > Decimal("0.000001"):
        raise ValueError(f"«{valor}» tiene más de 2 decimales")
    if abs(redondeado) > LIMITE:
        raise ValueError(f"«{valor}» es demasiado grande")
    return redondeado


def _conteo(valor: Any) -> int | None:
    if valor is None:
        return None
    numero = _decimal(valor)
    if numero != numero.to_integral_value():
        raise ValueError(f"«{valor}» debe ser un número entero")
    if numero < 0:
        raise ValueError("no puede ser negativo")
    return int(numero)


Puntos = Annotated[Decimal, BeforeValidator(_decimal)]
Conteo = Annotated[int | None, BeforeValidator(_conteo)]


class FilaCarga(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    fila: int = Field(gt=0)
    id: None = None
    periodo: str | None = None
    fila_origen: Conteo = None
    nombre: str = Field(min_length=1, max_length=200)
    comunidad: str
    microproyecto: str
    rol: CodigoRol = CodigoRol.VOLUNTARIADO
    puntos_pendientes_inicio: Puntos
    puntos_acumulados: Puntos
    puntos_pendientes: Puntos
    brigadas_simples: Conteo = None
    brigadas_dobles: Conteo = None
    eventos_recaudacion: Conteo = None
    ausencias_eventos: Conteo = None
    ausencias_simples: Conteo = None
    ausencias_dobles: Conteo = None
    dias_fase_contacto: Conteo = None

    @field_validator("id", mode="before")
    @classmethod
    def _sin_id(cls, valor: Any) -> None:
        if valor is not None:
            raise ValueError("por ahora debe ir vacía: la carga solo da de alta personas nuevas")
        return None

    @field_validator("periodo", "microproyecto", mode="before")
    @classmethod
    def _mayusculas(cls, valor: Any) -> Any:
        return valor.upper() if isinstance(valor, str) else valor

    @field_validator("rol", mode="before")
    @classmethod
    def _rol(cls, valor: Any) -> Any:
        if valor is None:
            return CodigoRol.VOLUNTARIADO
        return "_".join(str(valor).upper().split())

    @property
    def referencia(self) -> str:
        """Cómo se nombra el renglón en los mensajes, sin datos personales."""
        if self.fila_origen is None:
            return f"fila {self.fila}"
        return f"fila {self.fila} (#{self.fila_origen})"

    def conteos(self) -> dict[str, int | None]:
        return {
            "BRIGADA_SIMPLE": self.brigadas_simples,
            "BRIGADA_DOBLE": self.brigadas_dobles,
            "EVENTO_RECAUDACION": self.eventos_recaudacion,
            "AUSENCIA_EVENTO": self.ausencias_eventos,
            "AUSENCIA_SIMPLE": self.ausencias_simples,
            "AUSENCIA_DOBLE": self.ausencias_dobles,
            "FASE_CONTACTO": self.dias_fase_contacto,
        }


# Todo llega como texto o vacío, así que un tipo incorrecto significa celda vacía.
MENSAJES = {
    "missing": "falta",
    "string_type": "no puede ir vacío",
    "string_too_short": "no puede ir vacío",
    "string_too_long": "es demasiado largo",
    "enum": "rol desconocido",
}


def validar(renglon: dict[str, Any]) -> tuple[FilaCarga | None, list[str]]:
    try:
        return FilaCarga.model_validate(renglon), []
    except ValidationError as exc:
        fila = renglon.get("fila")
        origen = renglon.get("fila_origen")
        referencia = f"fila {fila}" + (f" (#{origen})" if origen else "")
        mensajes = []
        for error in exc.errors(include_url=False, include_input=False):
            campo = ".".join(str(p) for p in error["loc"]) or "renglón"
            mensaje = MENSAJES.get(error["type"]) or error["msg"].removeprefix("Value error, ")
            mensajes.append(f"{referencia}, {campo}: {mensaje}")
        return None, mensajes
