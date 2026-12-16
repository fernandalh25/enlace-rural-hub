from enum import StrEnum


class CodigoRol(StrEnum):
    MESA = "MESA"
    COORDINADOR = "COORDINADOR"
    COORDINADOR_FAP = "COORDINADOR_FAP"
    COORDINADOR_COMUNIDAD = "COORDINADOR_COMUNIDAD"
    VOLUNTARIADO = "VOLUNTARIADO"


class EstadoPeriodo(StrEnum):
    PLANEADO = "PLANEADO"
    ABIERTO = "ABIERTO"
    CERRADO = "CERRADO"


class OrigenSaldo(StrEnum):
    NUEVO = "NUEVO"
    ARRASTRE = "ARRASTRE"
    IMPORTACION = "IMPORTACION"


class ClaseMovimiento(StrEnum):
    REGISTRO = "REGISTRO"
    AJUSTE = "AJUSTE"
    REVERSO = "REVERSO"


class CodigoTipo(StrEnum):
    BRIGADA_SIMPLE = "BRIGADA_SIMPLE"
    BRIGADA_DOBLE = "BRIGADA_DOBLE"
    EVENTO_RECAUDACION = "EVENTO_RECAUDACION"
    AUSENCIA_SIMPLE = "AUSENCIA_SIMPLE"
    AUSENCIA_DOBLE = "AUSENCIA_DOBLE"
    AUSENCIA_EVENTO = "AUSENCIA_EVENTO"
    FASE_CONTACTO = "FASE_CONTACTO"
    AJUSTE_PUNTOS = "AJUSTE_PUNTOS"


class TipoImportacion(StrEnum):
    PUNTOS = "PUNTOS"
    PRESUPUESTO = "PRESUPUESTO"
    CUOTAS = "CUOTAS"


class EstadoPresupuesto(StrEnum):
    """Planeación. El cierre financiero es `EstadoFinanciero`."""

    BORRADOR = "BORRADOR"
    APROBADO = "APROBADO"


class EstadoFinanciero(StrEnum):
    ABIERTO = "ABIERTO"
    CERRADO = "CERRADO"


class TipoCuota(StrEnum):
    ORDINARIA = "ORDINARIA"
    ULTIMA_BRIGADA = "ULTIMA_BRIGADA"
    ESPECIAL = "ESPECIAL"
    CUOTA_CERO = "CUOTA_CERO"


class OrigenPago(StrEnum):
    HISTORICO = "HISTORICO"
    CAJA = "CAJA"


class TipoAjuste(StrEnum):
    REDONDEO = "REDONDEO"
    CANCELACION = "CANCELACION"
    CORRECCION = "CORRECCION"
    SALDO_A_FAVOR = "SALDO_A_FAVOR"


class EstadoRifaParticipacion(StrEnum):
    PENDIENTE = "PENDIENTE"
    PARCIAL = "PARCIAL"
    CUMPLIDO = "CUMPLIDO"


class TipoBrigada(StrEnum):
    SIMPLE = "SIMPLE"
    DOBLE = "DOBLE"


class TipoFondo(StrEnum):
    GENERAL = "GENERAL"
    MICROPROYECTO = "MICROPROYECTO"


class Periodicidad(StrEnum):
    MENSUAL = "MENSUAL"
    ANUAL = "ANUAL"
    UNICA = "UNICA"
