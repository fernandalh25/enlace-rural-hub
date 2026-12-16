"""Entradas de la API de cobranza, recaudación y fondos (etapas 8 y 9).

Todas rechazan campos desconocidos (`Entrada`). El dinero se acepta como texto o número con
dos decimales como máximo y se devuelve siempre como texto.
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import Field

from app.schemas.comun import Dinero, Entrada
from app.schemas.presupuesto import TipoBrigada, VersionLeida

Motivo = Annotated[str, Field(min_length=1, max_length=500)]
Texto = Annotated[str, Field(max_length=200)]
DineroPositivo = Annotated[Dinero, Field(gt=0)]


class ConVersion(Entrada):
    version: VersionLeida


class ConMotivo(Entrada):
    motivo: Motivo


class ConVersionYMotivo(Entrada):
    version: VersionLeida
    motivo: Motivo


# --- Cuotas y pagos -----------------------------------------------------------------


class CuotaPorPersona(Entrada):
    integrante_id: int
    tipo: Literal["ORDINARIA", "ULTIMA_BRIGADA", "ESPECIAL", "CUOTA_CERO"] = "ORDINARIA"
    monto: DineroPositivo | None = None
    motivo: Motivo | None = None


class AsignarCuotas(Entrada):
    cuotas: Annotated[list[CuotaPorPersona], Field(min_length=1, max_length=200)]


class NuevoPago(Entrada):
    integrante_id: int
    monto: DineroPositivo
    fecha: date
    referencia: Texto | None = None
    nota: Annotated[str, Field(max_length=500)] | None = None


class NuevoAjuste(Entrada):
    tipo: Literal["CANCELACION", "CORRECCION", "REDONDEO", "SALDO_A_FAVOR"]
    obligacion_id: int | None = None
    pago_id: int | None = None
    monto: Dinero | None = Field(None, description="Con signo; no aplica a CANCELACION")
    motivo: Motivo


class ValidarComprobante(Entrada):
    version: VersionLeida
    nota: Annotated[str, Field(max_length=500)] | None = None


class LigarAntecedente(Entrada):
    integrante_id: int


class NuevoComprobantePago(Entrada):
    monto: DineroPositivo
    fecha_pago: date
    referencia: Texto | None = None
    comprobante_id: int


# --- Rifas, ingresos y eventos ------------------------------------------------------


class NuevaRifa(Entrada):
    codigo: Annotated[str, Field(pattern=r"^[A-Z0-9_-]{1,10}$")]
    nombre: Annotated[str, Field(min_length=1, max_length=120)]
    boletos_por_integrante: Annotated[int, Field(gt=0, le=1000)]
    precio_boleto: DineroPositivo
    fecha_anuncio: date | None = None
    fecha_limite: date | None = None
    fecha_sorteo: date | None = None
    meta_recaudacion: DineroPositivo | None = None


class CambioRifa(Entrada):
    version: VersionLeida
    nombre: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    boletos_por_integrante: Annotated[int, Field(gt=0, le=1000)] | None = None
    precio_boleto: DineroPositivo | None = None
    fecha_anuncio: date | None = None
    fecha_limite: date | None = None
    fecha_sorteo: date | None = None
    meta_recaudacion: DineroPositivo | None = None
    estado: Literal["BORRADOR", "PUBLICADA", "CERRADA", "CANCELADA"] | None = None


class AsignarParticipaciones(Entrada):
    integrante_ids: Annotated[list[int], Field(max_length=500)] | None = Field(
        None, description="Sin lista: todos los integrantes activos que aún no participan"
    )


class CambioParticipacion(Entrada):
    version: VersionLeida
    boletos_asignados: Annotated[int, Field(ge=0, le=1000)] | None = None
    boletos_vendidos: Annotated[int, Field(ge=0, le=1000)] | None = None


class EntregaRifa(Entrada):
    boletos: Annotated[int, Field(gt=0, le=1000)]
    monto: DineroPositivo | None = Field(None, description="Sin valor: boletos × precio")
    fecha: date
    referencia: Texto | None = None


class NuevoIngreso(Entrada):
    tipo: Literal["DONATIVO", "VENTA_EVENTO", "OTRO"]
    monto: DineroPositivo
    fecha: date
    descripcion: Annotated[str, Field(min_length=1, max_length=500)]
    referencia: Texto | None = None
    actividad_id: int | None = None
    comprobante_id: int | None = None
    fondo_periodo_id: int | None = Field(None, description="Solo donativos: asignarlo a un fondo")
    monto_fondo: DineroPositivo | None = None


class NuevoEvento(Entrada):
    nombre: Annotated[str, Field(min_length=1, max_length=200)]
    fecha_inicio: date
    fecha_fin: date


class CambioEvento(Entrada):
    version: VersionLeida
    nombre: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    estado: Literal["REALIZADA", "CANCELADA"] | None = None
    motivo: Motivo | None = None


# --- Fondos, gastos y reembolsos ----------------------------------------------------


class CambioFondo(Entrada):
    version: VersionLeida
    asignacion_nueva: Annotated[Dinero, Field(ge=0)] | None = None
    arrastre_confirmado: Annotated[Dinero, Field(ge=0)] | None = None
    motivo: Motivo | None = None


class NuevaAsignacionFondo(Entrada):
    origen: Literal["DONATIVO", "REASIGNACION", "CORRECCION"]
    monto: Dinero
    ingreso_id: int | None = None
    motivo: Motivo


class NuevoResponsable(Entrada):
    integrante_id: int


class MovimientoCustodia(Entrada):
    tipo: Literal["ENTREGA", "DEVOLUCION"]
    custodio_id: int
    monto: DineroPositivo
    fecha: date
    referencia: Texto | None = None
    nota: Annotated[str, Field(max_length=500)] | None = None


class DestinoGasto(Entrada):
    monto: DineroPositivo
    fondo_periodo_id: int | None = None
    actividad_id: int | None = None
    gasto_operativo_id: int | None = None


class NuevoGasto(Entrada):
    categoria: Literal["PRESUPUESTO_COMUNIDAD", "PRESUPUESTO_MP", "ADMINISTRATIVO", "INSUMOS_EVENTO"]
    monto: DineroPositivo
    fecha: date
    descripcion: Annotated[str, Field(min_length=1, max_length=500)]
    proveedor: Texto | None = None
    cuenta: Literal["CENTRAL", "CUSTODIA"] = "CENTRAL"
    custodio_id: int | None = None
    comprobante_id: int | None = None
    referencia: Texto | None = None
    asignaciones: Annotated[list[DestinoGasto], Field(min_length=1, max_length=20)]


class GastoDeFondo(Entrada):
    """Gasto que registra un responsable con el efectivo que tiene del fondo."""

    monto: DineroPositivo
    fecha: date
    descripcion: Annotated[str, Field(min_length=1, max_length=500)]
    proveedor: Texto | None = None
    comprobante_id: int | None = None


class ComprobanteDeGasto(Entrada):
    version: VersionLeida
    comprobante_id: int


class PagoReembolso(Entrada):
    version: VersionLeida
    fecha: date
    referencia: Texto | None = None


class NuevoReembolso(Entrada):
    fondo_periodo_id: int
    monto: DineroPositivo
    concepto: Annotated[str, Field(min_length=1, max_length=500)]
    fecha_gasto: date
    comprobante_id: int


class AperturaCaja(Entrada):
    saldo_general_inicial: Annotated[Dinero, Field(ge=0)]
    saldo_central: Annotated[Dinero, Field(ge=0)] | None = None
    saldo_custodia: Annotated[Dinero, Field(ge=0)] | None = None
    referencia: Annotated[str, Field(min_length=1, max_length=200)]


# --- Simulación ---------------------------------------------------------------------


class TarifaSimulada(Entrada):
    comunidad_id: int
    tipo_brigada: TipoBrigada
    plazas: int
    monto: Annotated[Dinero, Field(ge=0)]


class PlanSimulado(Entrada):
    comunidad_id: int
    tipo_brigada: TipoBrigada
    plazas: int
    cantidad: Annotated[int, Field(ge=0, le=30)]


class FondoSimulado(Entrada):
    fondo_periodo_id: int
    asignacion_nueva: Annotated[Dinero, Field(ge=0)]


class SupuestoSimulado(Entrada):
    codigo: Annotated[str, Field(pattern=r"^[A-Z0-9_]+$")]
    monto: Annotated[Dinero, Field(ge=0)]
    activo: bool | None = None


class Simulacion(Entrada):
    cuota: Annotated[Dinero, Field(gt=0)] | None = None
    tarifas: Annotated[list[TarifaSimulada], Field(max_length=100)] = []
    plan: Annotated[list[PlanSimulado], Field(max_length=100)] = []
    fondos: Annotated[list[FondoSimulado], Field(max_length=100)] = []
    supuestos: Annotated[list[SupuestoSimulado], Field(max_length=20)] = []
