from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

# En JSON los puntos se envían como número, no como texto.
Numero = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]


def _texto_dinero(valor: Decimal) -> str:
    return str(valor.quantize(Decimal("0.01")))


# El dinero va como texto decimal con dos decimales ("2401.00"), nunca como float. En la
# entrada se acepta texto o número, con centavos como máximo.
Dinero = Annotated[
    Decimal,
    Field(max_digits=14, decimal_places=2),
    PlainSerializer(_texto_dinero, return_type=str, when_used="json"),
]


class Entrada(BaseModel):
    """Rechaza campos desconocidos, por ejemplo un intento de cambiar la comunidad."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Mensaje(BaseModel):
    detalle: str
