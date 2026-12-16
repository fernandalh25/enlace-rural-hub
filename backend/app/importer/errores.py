class ArchivoInvalidoError(Exception):
    """El archivo no se puede cargar. Los mensajes no incluyen nombres de personas."""

    def __init__(self, errores: list[str]):
        super().__init__("; ".join(errores))
        self.errores = errores
