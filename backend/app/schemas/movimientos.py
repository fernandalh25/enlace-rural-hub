from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import ClaseMovimiento, CodigoTipo
from app.schemas.comun import Entrada, Numero
from app.services.lotes import MAX_ELEMENTOS


class ElementoLote(Entrada):
    integrante_id: int
    tipo: CodigoTipo
    cantidad: Decimal = Field(
        description="Asistencias, ausencias o días (entero positivo); en ajustes puede ser negativa"
    )


class NuevoLote(Entrada):
    lote_id: UUID = Field(description="Lo genera el frontend; repetirlo no duplica el lote")
    descripcion: str = Field(min_length=1, max_length=200)
    clase: Literal["REGISTRO", "AJUSTE"]
    fecha_actividad: date | None = None
    motivo: str | None = Field(default=None, max_length=500)
    elementos: list[ElementoLote] = Field(min_length=1, max_length=MAX_ELEMENTOS)
    actividad_id: int | None = Field(
        default=None,
        description="Brigada o evento de Presupuesto al que corresponde el lote (opcional)",
    )


class Reverso(Entrada):
    motivo: str = Field(min_length=1, max_length=500)


class Movimiento(BaseModel):
    id: int
    integrante_id: int
    periodo: str
    tipo: CodigoTipo
    tipo_nombre: str
    clase: ClaseMovimiento
    cantidad: Numero
    peso_aplicado: Numero
    puntos: Numero
    fecha_actividad: date | None
    motivo: str | None
    lote_id: UUID | None
    lote_descripcion: str | None
    revierte_id: int | None
    revertido: bool
    creado_en: datetime
    creado_por_nombre: str | None = Field(description="Solo para Mesa")


class LoteRegistrado(BaseModel):
    lote_id: UUID
    repetido: bool = Field(description="True si este lote ya se había registrado antes")
    movimientos: list[Movimiento]


class Historial(BaseModel):
    total: int
    pagina: int
    por_pagina: int
    elementos: list[Movimiento]


class ErrorElemento(BaseModel):
    indice: int
    integrante_id: int
    detalle: str


class LoteRechazado(BaseModel):
    detalle: str
    errores: list[ErrorElemento]
