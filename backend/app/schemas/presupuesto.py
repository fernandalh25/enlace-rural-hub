"""Esquemas de la API de Presupuesto. El dinero va como texto decimal (`Dinero`)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from app.schemas.comun import Dinero, Entrada

TipoBrigada = Literal["SIMPLE", "DOBLE"]
VersionLeida = Annotated[
    int, Field(ge=1, description="La versión que se leyó; si cambió, la respuesta es 409")
]


# --- Semestre -----------------------------------------------------------------------


class SemestreResumen(BaseModel):
    periodo: str
    estado: str
    estado_financiero: str
    estado_periodo: str
    cuota_total: Dinero
    version: int


class Parcialidad(BaseModel):
    numero: int
    fecha_limite: date
    monto: Dinero
    version: int


class AperturaCaja(BaseModel):
    saldo_general_inicial: Dinero
    referencia: str
    confirmado_en: datetime


class GastoOperativo(BaseModel):
    id: int
    codigo: str
    concepto: str
    periodicidad: str
    costo_unitario: Dinero
    cantidad_semestre: Decimal
    activo: bool


class Responsable(BaseModel):
    integrante_id: int
    nombre: str


class FondoSemestre(BaseModel):
    fondo_periodo_id: int
    fondo_id: int
    comunidad: str
    microproyecto: str | None
    asignacion_nueva: Dinero
    arrastre_confirmado: Dinero | None = Field(description="null = por confirmar, no cero")
    estado: str
    responsables: list[Responsable]


class SemestreDetalle(BaseModel):
    periodo: str
    estado_periodo: str
    version: int
    estado: str
    estado_financiero: str
    aprobado_por: int | None
    aprobado_en: datetime | None
    cerrado_por: int | None
    cerrado_en: datetime | None
    cuota_total: Dinero
    cupo_minimo: int
    capacidad_habitual: int
    fase_habilitada: bool
    parcialidades: list[Parcialidad]
    apertura_caja: AperturaCaja | None = Field(description="null = saldo por confirmar")
    gastos_operativos: list[GastoOperativo]
    fondos: list[FondoSemestre]
    es_demo: bool = Field(description="True solo en la base de demo")


class CambioSemestre(Entrada):
    version: VersionLeida
    cupo_minimo: int | None = Field(default=None, ge=1, le=60)
    capacidad_habitual: int | None = Field(default=None, ge=1, le=60)
    fase_habilitada: bool | None = None


class NuevaParcialidad(Entrada):
    fecha_limite: date
    monto: Dinero = Field(gt=0)


class NuevaCuota(Entrada):
    version: VersionLeida
    cuota_total: Dinero = Field(gt=0)
    parcialidades: list[NuevaParcialidad] = Field(min_length=1, max_length=12)
    motivo: str | None = Field(
        default=None,
        max_length=500,
        description="Obligatorio si el presupuesto está aprobado o ya hay cuotas asignadas",
    )


class Revision(BaseModel):
    numero: int
    tipo: str
    motivo: str | None
    creado_en: datetime
    creado_por: int | None
    linea_base: dict[str, Any] = Field(description="Cifras guardadas, con el dinero como texto")
    cambios: dict[str, Any] | None


class ConVersion(Entrada):
    version: VersionLeida


class ConMotivo(Entrada):
    version: VersionLeida
    motivo: str = Field(min_length=1, max_length=500)


class ResultadoSemestre(BaseModel):
    semestre: SemestreDetalle
    revision: Revision | None = Field(description="Línea base nueva, si se creó")
    advertencias: list[str]


class ProyeccionCuotas(BaseModel):
    fuente: str
    cuota_ordinaria: Dinero
    integrantes_activos: int
    cuotas_de_inactivos_excluidas: int
    ingreso_esperado_cuotas: Dinero
    ingreso_objetivo_por_integrante: Dinero


class ResultadoCuota(ResultadoSemestre):
    parcialidades_cambiadas: int
    obligaciones_existentes: int = Field(description="No cambian; se corrigen con ajustes")
    antes: ProyeccionCuotas
    despues: ProyeccionCuotas


# --- Tarifas y plan -----------------------------------------------------------------


class Tarifa(BaseModel):
    id: int
    comunidad_id: int
    comunidad: str
    tipo_brigada: str
    plazas: int
    monto: Dinero
    incluye_iva: bool
    version: int
    reemplazada_en: datetime | None


class NuevaTarifa(Entrada):
    version: int | None = Field(default=None, ge=1, description="Obligatoria si ya existe")
    monto: Dinero = Field(gt=0)
    incluye_iva: bool
    motivo: str | None = Field(
        default=None, max_length=500, description="Obligatorio si el presupuesto está aprobado"
    )


class ResultadoTarifa(BaseModel):
    tarifa: Tarifa
    salidas_actualizadas: list[int] = Field(description="Programadas sin precio confirmado")
    salidas_con_precio_confirmado: list[int] = Field(description="Conservan su costo")
    revision: Revision | None
    advertencias: list[str]


class LineaPlan(BaseModel):
    comunidad_id: int
    comunidad: str
    tipo_brigada: str
    plazas: int
    cantidad: int
    version: int | None = Field(description="null: hay salidas pero no línea en el plan")
    programadas: int
    realizadas: int
    canceladas: int
    por_programar: int
    tarifa_id: int | None
    tarifa_vigente: Dinero | None
    costo_proyectado: Dinero


class NuevaLineaPlan(Entrada):
    version: int | None = Field(default=None, ge=1, description="Obligatoria si ya existe")
    cantidad: int = Field(ge=0, le=30)
    motivo: str | None = Field(
        default=None, max_length=500, description="Obligatorio si el presupuesto está aprobado"
    )


class ResultadoPlan(BaseModel):
    linea: LineaPlan
    revision: Revision | None
    advertencias: list[str]


# --- Brigadas -----------------------------------------------------------------------


class Salida(BaseModel):
    id: int
    version: int
    comunidad_id: int
    comunidad: str
    tipo_brigada: str
    plazas: int
    fecha_salida: date
    fecha_regreso: date
    participantes: int | None
    personas_con_puntos: int = Field(description="Con asistencia registrada en Voluntariado")
    estado: str
    motivo_cancelacion: str | None
    tarifa_id: int
    costo_previsto: Dinero
    costo_real: Dinero | None
    precio_confirmado: bool
    precio_confirmado_en: datetime | None
    excepcion_cupo_motivo: str | None
    pagada: bool
    simulado: bool


class Brigada(BaseModel):
    id: int
    version: int
    periodo: str
    nombre: str
    fecha_inicio: date
    fecha_fin: date
    estado: str
    motivo_cancelacion: str | None
    simulado: bool
    salidas: list[Salida]
    advertencias: list[str]


class NuevaSalida(Entrada):
    comunidad_id: int
    tipo_brigada: TipoBrigada
    plazas: int = Field(ge=1, le=60)
    fecha_salida: date
    fecha_regreso: date


class NuevaBrigada(Entrada):
    periodo: str = Field(pattern=r"^[OP]\d{2}$")
    nombre: str = Field(min_length=1, max_length=200)
    salidas: list[NuevaSalida] = Field(min_length=1, max_length=10)


class CambioBrigada(Entrada):
    version: VersionLeida
    nombre: str = Field(min_length=1, max_length=200)


class SalidaAgregada(Entrada):
    version: int = Field(ge=1, description="Versión de la brigada")
    salida: NuevaSalida


class CambioSalida(Entrada):
    version: VersionLeida
    fecha_salida: date | None = None
    fecha_regreso: date | None = None
    tipo_brigada: TipoBrigada | None = None
    plazas: int | None = Field(default=None, ge=1, le=60)
    participantes: int | None = Field(default=None, ge=0, le=200)


class PrecioSalida(Entrada):
    version: VersionLeida
    costo: Dinero | None = Field(default=None, ge=0, description="Sin valor: el costo previsto")
    motivo: str | None = Field(
        default=None, max_length=500, description="Obligatorio al cambiar un precio confirmado"
    )


class Realizacion(Entrada):
    version: VersionLeida
    participantes: int = Field(ge=0, le=200)
    costo_real: Dinero | None = Field(default=None, ge=0, description="Sin valor: el previsto")
    excepcion_motivo: str | None = Field(
        default=None,
        max_length=500,
        description="Obligatorio si los participantes no llegan al cupo mínimo",
    )


# --- Transporte ---------------------------------------------------------------------


class SalidaPorPagar(BaseModel):
    id: int
    brigada: str
    comunidad: str
    tipo_brigada: str
    fecha_salida: date
    participantes: int | None
    costo_real: Dinero


class SemanaPorPagar(BaseModel):
    semana: date = Field(description="Lunes de la semana")
    salidas: list[SalidaPorPagar]
    total: Dinero


class NuevoPagoTransporte(Entrada):
    fecha: date
    salida_ids: list[int] = Field(min_length=1, max_length=50)
    proveedor: str = Field(min_length=1, max_length=200)
    referencia: str | None = Field(default=None, max_length=200)
    nota: str | None = Field(default=None, max_length=500)


class PagoTransporte(BaseModel):
    gasto_id: int
    movimiento_caja_id: int
    fecha: date
    monto: Dinero
    proveedor: str
    salida_ids: list[int]
    comprobacion: str = Field(description="PENDIENTE hasta adjuntar el comprobante")
    advertencias: list[str]


# --- Proyección ---------------------------------------------------------------------


class CuotasProyectadas(BaseModel):
    proyectado: Dinero
    fuente: str
    integrantes_activos: int
    cuotas_de_inactivos_excluidas: int


class RifaProyectada(BaseModel):
    codigo: str
    nombre: str
    base: str
    proyectado: Dinero


class RifasProyectadas(BaseModel):
    proyectado: Dinero
    cumplimiento_historico: int = Field(description="Participaciones cumplidas sin ingreso")
    rifas: list[RifaProyectada]


class Supuesto(BaseModel):
    codigo: str
    nombre: str
    descripcion: str | None
    monto: Dinero
    simulado: bool


class IngresosProyectados(BaseModel):
    cuotas: CuotasProyectadas
    rifas: RifasProyectadas
    supuestos: list[Supuesto] = Field(description="Solo en la demo; no son dinero")
    total_supuestos: Dinero
    total: Dinero


class IngresosRecibidos(BaseModel):
    cuotas_historicas: Dinero = Field(description="Pagos de la carga histórica, sin caja")
    cuotas_caja: Dinero
    rifas: Dinero
    donativos: Dinero
    ventas_eventos: Dinero
    otros: Dinero
    total: Dinero


class Transporte(BaseModel):
    proyectado: Dinero
    programado: Dinero
    realizado: Dinero
    pagado: Dinero
    salidas_canceladas: int
    por_linea: list[LineaPlan]


class EgresosProyectados(BaseModel):
    transporte: Transporte
    gastos_operativos: Dinero
    fondos: Dinero
    asignaciones_adicionales_fondos: Dinero
    total: Dinero


class Caja(BaseModel):
    estado: Literal["CONFIRMADA", "POR_CONFIRMAR"]
    apertura: Dinero | None
    entradas: Dinero
    salidas: Dinero
    movimientos_netos: Dinero
    disponible: Dinero | None = Field(description="null mientras no se confirme la apertura")


class CifraComparada(BaseModel):
    linea_base: Dinero
    vigente: Dinero
    diferencia: Dinero


class ComparacionLineaBase(BaseModel):
    revision: int
    tipo: str
    motivo: str | None
    creada_en: datetime
    cifras: dict[str, CifraComparada]


class ParcialidadProyectada(BaseModel):
    numero: int
    fecha_limite: date
    monto: Dinero


class Proyeccion(BaseModel):
    periodo: str
    calculado_en: datetime
    estado: str
    estado_financiero: str
    cuota_total: Dinero
    parcialidades: list[ParcialidadProyectada]
    ingresos_proyectados: IngresosProyectados
    ingresos_recibidos: IngresosRecibidos
    egresos_proyectados: EgresosProyectados
    resultado_proyectado: Dinero
    comprometido: Dinero
    caja: Caja
    linea_base: ComparacionLineaBase | None
    advertencias: list[str]


# --- Supuestos de la demo -----------------------------------------------------------


class SupuestoDemo(BaseModel):
    codigo: str
    nombre: str
    descripcion: str | None
    monto: Dinero
    activo: bool
    simulado: bool
    version: int


class CambioSupuesto(Entrada):
    version: VersionLeida
    monto: Dinero | None = Field(default=None, ge=0)
    activo: bool | None = None
