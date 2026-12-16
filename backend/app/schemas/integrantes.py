from datetime import date, datetime

from pydantic import BaseModel, Field

from app.models.enums import CodigoRol, OrigenSaldo
from app.schemas.comun import Entrada, Numero


class Comunidad(BaseModel):
    id: int
    nombre: str


class Catalogo(BaseModel):
    id: int
    codigo: str


class RolCatalogo(BaseModel):
    codigo: CodigoRol
    nombre: str


class TipoCatalogo(BaseModel):
    codigo: str
    nombre: str
    unidad: str
    puntos_por_unidad: Numero | None
    cantidad_maxima_anual: Numero | None
    cuenta_para_meta: bool = Field(description="Si suma al avance del semestre")


class Catalogos(BaseModel):
    periodo_abierto: str | None
    # Solo se registran actividades posteriores a esta fecha.
    fecha_corte: date | None
    meta_semestre: Numero | None
    comunidades: list[Comunidad]
    microproyectos: list[Catalogo]
    roles: list[RolCatalogo]
    tipos_movimiento: list[TipoCatalogo]


class ElementoListado(BaseModel):
    id: int
    nombre: str
    activo: bool
    comunidad: str
    microproyecto: str | None
    rol: CodigoRol | None
    puntos_iniciales: Numero | None
    puntos_acumulados: Numero | None
    puntos_pendientes: Numero | None


class ResumenListado(BaseModel):
    personas: int
    con_puntos_pendientes: int
    promedio_pendientes: Numero | None


class Listado(BaseModel):
    periodo: str
    pagina: int
    por_pagina: int
    resumen: ResumenListado
    elementos: list[ElementoListado]


class NuevoIntegrante(Entrada):
    nombre: str = Field(min_length=1, max_length=200)
    comunidad_id: int
    microproyecto_id: int
    fecha_ingreso: date


class EdicionIntegrante(Entrada):
    nombre: str | None = Field(default=None, min_length=1, max_length=200)
    activo: bool | None = None


class CambioRol(Entrada):
    rol: CodigoRol


class CambioMicroproyecto(Entrada):
    microproyecto_id: int
    desde: date


class NuevaCuenta(Entrada):
    email: str = Field(min_length=3, max_length=254)


class EdicionCuenta(Entrada):
    activo: bool | None = None
    restablecer_password: bool = False


class Cuenta(BaseModel):
    email: str
    activo: bool
    debe_cambiar_password: bool
    password_temporal: str | None = Field(
        default=None, description="Solo se envía al crear o restablecer; no se puede recuperar."
    )


class MicroproyectoActual(BaseModel):
    id: int
    codigo: str
    desde: date


class RolActual(BaseModel):
    codigo: CodigoRol
    nombre: str
    desde: datetime


class Saldo(BaseModel):
    puntos_iniciales: Numero
    puntos_acumulados: Numero
    puntos_pendientes: Numero
    origen: OrigenSaldo


class Progreso(BaseModel):
    meta_liberacion: Numero
    liberacion_pct: Numero
    meta_semestre: Numero | None = Field(
        description="Lo que pide el semestre o, si debía menos al empezarlo, lo que debía"
    )
    puntos_semestre: Numero = Field(
        description="Brigadas y recaudaciones del semestre, menos ausencias (con lo importado)"
    )
    semestre_pct: Numero | None = Field(
        description="Vacío si empezó el semestre sin puntos pendientes o sin meta definida"
    )
    meta_semestre_cumplida: bool


class FilaResumen(BaseModel):
    tipo: str
    nombre: str
    unidad: str
    valores: list[Numero | None] = Field(description="En el mismo orden que `columnas`")
    total: Numero


class ResumenActividades(BaseModel):
    columnas: list[str]
    filas: list[FilaResumen]


class CorteImportado(BaseModel):
    periodo: str
    inicio_origen: Numero
    realizados_origen: Numero
    debes_origen: Numero


class HistorialRol(BaseModel):
    codigo: CodigoRol
    nombre: str
    desde: datetime
    hasta: datetime | None


class HistorialMicroproyecto(BaseModel):
    codigo: str
    desde: date
    hasta: date | None


class CuentaResumen(BaseModel):
    email: str
    activo: bool
    debe_cambiar_password: bool


class Administracion(BaseModel):
    cuenta: CuentaResumen | None
    historial_roles: list[HistorialRol]
    historial_microproyectos: list[HistorialMicroproyecto]


class Expediente(BaseModel):
    id: int
    nombre: str
    activo: bool
    comunidad: Comunidad
    microproyecto: MicroproyectoActual | None
    rol: RolActual | None
    periodo: str
    saldo: Saldo | None
    progreso: Progreso | None
    resumen: ResumenActividades
    corte_importado: CorteImportado | None
    puede_editar: bool
    administracion: Administracion | None = Field(description="Solo para Mesa")
