from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, PlainSerializer

# En JSON los puntos se envían como número, no como texto.
Numero = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]


class Entrada(BaseModel):
    """Rechaza campos desconocidos, por ejemplo un intento de cambiar la comunidad."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Mensaje(BaseModel):
    detalle: str
