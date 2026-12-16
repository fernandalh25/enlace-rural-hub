class ReglaDeNegocioError(ValueError):
    """La operación no cumple una regla del sistema."""


class NoEncontradoError(LookupError):
    """No existe o quien consulta no tiene permiso para verlo."""


class ConflictoError(ValueError):
    """Choca con un dato existente, como un correo ya registrado."""


class LoteInvalidoError(ReglaDeNegocioError):
    """Al menos un elemento del lote falló; no se guardó ninguno."""

    def __init__(self, errores: list[dict]) -> None:
        super().__init__("No se guardó el lote porque algunos elementos tienen errores")
        self.errores = errores


class ValidacionError(ReglaDeNegocioError):
    """Varias reglas fallaron a la vez; se informan todas juntas."""

    def __init__(self, detalle: str, errores: list[dict]) -> None:
        super().__init__(detalle)
        self.errores = errores
