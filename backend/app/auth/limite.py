"""Límite de intentos fallidos de inicio de sesión.

Se guarda en memoria: se reinicia con la API y solo funciona con una instancia.
"""

import time
from collections import defaultdict, deque
from threading import Lock

MAX_INTENTOS = 5
VENTANA_SEGUNDOS = 15 * 60


class LimiteIntentos:
    def __init__(self) -> None:
        self._fallos: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _limpiar_viejos(self, clave: str, ahora: float) -> deque[float]:
        fallos = self._fallos[clave]
        while fallos and ahora - fallos[0] > VENTANA_SEGUNDOS:
            fallos.popleft()
        return fallos

    def bloqueado(self, clave: str) -> bool:
        with self._lock:
            return len(self._limpiar_viejos(clave, time.monotonic())) >= MAX_INTENTOS

    def registrar_fallo(self, clave: str) -> None:
        with self._lock:
            ahora = time.monotonic()
            self._limpiar_viejos(clave, ahora).append(ahora)

    def limpiar(self, clave: str) -> None:
        with self._lock:
            self._fallos.pop(clave, None)

    def reiniciar(self) -> None:
        with self._lock:
            self._fallos.clear()


limite_login = LimiteIntentos()
