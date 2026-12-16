"""Archivos privados: comprobantes de pago, facturas y tickets.

Los bytes van en un volumen privado (`COMPROBANTES_DIR`), fuera de Git y de la base; en la
base solo quedan los metadatos (`comprobantes`). Reglas:

- PDF, JPEG, PNG o WebP de hasta 10 MB. El tipo se decide por el contenido (firma del
  archivo), no por el nombre, y debe coincidir con el que declara el navegador.
- El mismo archivo (mismo SHA-256) no se registra dos veces: así una factura no puede
  respaldar dos reembolsos.
- La ruta la arma el servidor (`aaaa/mm/<sha256>.<ext>`); el nombre original solo se guarda
  como dato y nunca se usa para escribir en disco.
- Quién puede descargar un archivo lo decide `fondos.puede_ver_comprobante`.
"""

import hashlib
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Comprobante
from app.services.errores import ConflictoError, NoEncontradoError, ReglaDeNegocioError
from app.services.presupuesto import es_base_demo

TAMANO_MAXIMO = 10 * 1024 * 1024
DIRECTORIO_POR_OMISION = "/var/lib/enlace/comprobantes"
EXTENSIONES = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


def directorio() -> Path:
    return Path(os.environ.get("COMPROBANTES_DIR", DIRECTORIO_POR_OMISION))


def tipo_por_contenido(datos: bytes) -> str | None:
    if datos.startswith(b"%PDF-"):
        return "application/pdf"
    if datos.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if datos.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(datos) >= 12 and datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "image/webp"
    return None


def _nombre_seguro(nombre: str | None) -> str | None:
    """Solo para mostrarlo: sin rutas ni caracteres de control, y corto."""
    if not nombre:
        return None
    nombre = Path(nombre.replace("\\", "/")).name
    nombre = re.sub(r"[\x00-\x1f\x7f]", "", nombre).strip()
    return nombre[:255] or None


def guardar(
    session: Session,
    datos: bytes,
    *,
    tipo_declarado: str | None,
    nombre_original: str | None,
    integrante_id: int | None,
    usuario_id: int,
) -> Comprobante:
    """Valida y guarda el archivo; devuelve el registro (sin commit)."""
    if not datos:
        raise ReglaDeNegocioError("El archivo está vacío")
    if len(datos) > TAMANO_MAXIMO:
        raise ReglaDeNegocioError("El archivo pasa de 10 MB")
    tipo = tipo_por_contenido(datos)
    if tipo is None:
        raise ReglaDeNegocioError("Solo se aceptan archivos PDF, JPEG, PNG o WebP")
    declarado = (tipo_declarado or "").split(";")[0].strip().lower()
    if declarado and declarado != tipo:
        raise ReglaDeNegocioError("El contenido del archivo no corresponde a su tipo")

    sha256 = hashlib.sha256(datos).hexdigest()
    if session.scalar(select(Comprobante.id).where(Comprobante.sha256 == sha256)) is not None:
        raise ConflictoError(
            "Ese archivo ya se registró antes; un mismo comprobante no respalda dos movimientos"
        )
    momento = datetime.now(UTC)
    ruta = f"{momento:%Y}/{momento:%m}/{sha256}.{EXTENSIONES[tipo]}"
    _escribir(ruta, datos)
    comprobante = Comprobante(
        sha256=sha256,
        tipo_mime=tipo,
        tamano_bytes=len(datos),
        ruta=ruta,
        nombre_original=_nombre_seguro(nombre_original),
        integrante_id=integrante_id,
        subido_por=usuario_id,
        simulado=es_base_demo(session),
    )
    session.add(comprobante)
    session.flush()
    return comprobante


def _escribir(ruta: str, datos: bytes) -> None:
    """Escritura atómica con permisos solo para el dueño del proceso."""
    destino = directorio() / ruta
    destino.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporal = tempfile.mkstemp(dir=destino.parent, prefix=".subida-")
    try:
        with os.fdopen(descriptor, "wb") as archivo:
            archivo.write(datos)
            archivo.flush()
            os.fsync(archivo.fileno())
        os.chmod(temporal, 0o600)
        os.replace(temporal, destino)
    except BaseException:
        Path(temporal).unlink(missing_ok=True)
        raise


def leer(comprobante: Comprobante) -> bytes:
    base = directorio().resolve()
    ruta = (base / comprobante.ruta).resolve()
    if base not in ruta.parents:
        raise NoEncontradoError("No existe el archivo")
    try:
        return ruta.read_bytes()
    except FileNotFoundError:
        raise NoEncontradoError(
            "El archivo no está en el almacenamiento; restáuralo desde el respaldo"
        ) from None


def descripcion(comprobante: Comprobante | None) -> dict | None:
    if comprobante is None:
        return None
    return {
        "id": comprobante.id,
        "tipo_mime": comprobante.tipo_mime,
        "tamano_bytes": comprobante.tamano_bytes,
        "nombre_original": comprobante.nombre_original,
        "creado_en": comprobante.creado_en,
    }
