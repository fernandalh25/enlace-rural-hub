from datetime import datetime

from pydantic import BaseModel, Field

from app.auth.permisos import Acceso, AlcancePuntos
from app.models.enums import CodigoRol
from app.schemas.comun import Entrada


class Login(Entrada):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class Token(BaseModel):
    token: str
    tipo: str = "bearer"
    expira_en: datetime
    debe_cambiar_password: bool


class CambioPassword(Entrada):
    password_actual: str = Field(min_length=1, max_length=200)
    password_nueva: str = Field(min_length=1, max_length=200)


class ModuloAcceso(BaseModel):
    codigo: str
    nombre: str
    descripcion: str
    disponible: bool
    acceso: Acceso | None


class PersonaSesion(BaseModel):
    id: int
    nombre: str
    comunidad: str
    microproyecto: str | None


class Yo(BaseModel):
    usuario_id: int
    email: str
    integrante: PersonaSesion | None  # None en la cuenta de administración
    es_administracion: bool
    rol: CodigoRol
    alcance_puntos: AlcancePuntos
    puede_administrar: bool
    modulos: list[ModuloAcceso]
    modulo_inicial: str | None
    debe_cambiar_password: bool
    sesion_expira_en: datetime | None
