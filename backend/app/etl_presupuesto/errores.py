class ArchivoInvalidoError(Exception):
    """El archivo no se puede leer o no sigue el contrato de entrada."""

    def __init__(self, errores: list[str]):
        super().__init__("; ".join(errores))
        self.errores = errores
