"""Aplicación FastAPI de Enlace Rural Hub: una sola API con varios routers."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.api.rutas import (
    auth,
    catalogos,
    finanzas,
    finanzas_mesa,
    integrantes,
    movimientos,
    presupuesto,
)
from app.auth.dependencias import get_settings
from app.services.errores import (
    ConflictoError,
    LoteInvalidoError,
    NoEncontradoError,
    ReglaDeNegocioError,
    ValidacionError,
)

LONGITUD_MINIMA_SECRETO = 32


@asynccontextmanager
async def ciclo_de_vida(_: FastAPI) -> AsyncIterator[None]:
    secreto = get_settings().jwt_secret
    if secreto is None or len(secreto.get_secret_value()) < LONGITUD_MINIMA_SECRETO:
        raise RuntimeError(
            f"JWT_SECRET debe tener al menos {LONGITUD_MINIMA_SECRETO} caracteres"
        )
    yield


app = FastAPI(
    title="Enlace Rural Hub API",
    version="0.1.0",
    description="Gestión de voluntariado, puntos y presupuesto de Enlace Rural.",
    lifespan=ciclo_de_vida,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Nombre-Archivo"],
)


def _error(codigo: int, detalle: str, **extra) -> JSONResponse:
    return JSONResponse({"detalle": detalle, **extra}, status_code=codigo)


@app.exception_handler(HTTPException)
async def _http(_: Request, error: HTTPException) -> JSONResponse:
    return JSONResponse(
        {"detalle": error.detail}, status_code=error.status_code, headers=error.headers
    )


@app.exception_handler(LoteInvalidoError)
async def _lote(_: Request, error: LoteInvalidoError) -> JSONResponse:
    return _error(422, str(error), errores=error.errores)


@app.exception_handler(ValidacionError)
async def _validacion(_: Request, error: ValidacionError) -> JSONResponse:
    return _error(422, str(error), errores=error.errores)


@app.exception_handler(ReglaDeNegocioError)
async def _regla(_: Request, error: ReglaDeNegocioError) -> JSONResponse:
    return _error(422, str(error))


@app.exception_handler(NoEncontradoError)
async def _no_encontrado(_: Request, error: NoEncontradoError) -> JSONResponse:
    return _error(404, str(error))


@app.exception_handler(ConflictoError)
async def _conflicto(_: Request, error: ConflictoError) -> JSONResponse:
    return _error(409, str(error))


@app.exception_handler(IntegrityError)
async def _integridad(_: Request, error: IntegrityError) -> JSONResponse:
    """Una regla de la base que se saltó la validación del servicio (por ejemplo, dos
    solicitudes a la vez). Se informa sin detalles internos."""
    codigo = getattr(error.orig, "sqlstate", None)
    if codigo in ("23505", "23P01"):
        return _error(409, "Choca con un registro que ya existe; vuelve a cargar")
    if codigo == "23514":
        diagnostico = getattr(error.orig, "diag", None)
        mensaje = getattr(diagnostico, "message_primary", None) or "La operación no cumple una regla"
        return _error(422, mensaje)
    raise error


@app.get("/api/salud", tags=["Sistema"])
def salud() -> dict[str, str]:
    return {"estado": "ok"}


for modulo in (auth, catalogos, integrantes, movimientos, presupuesto, finanzas_mesa, finanzas):
    app.include_router(modulo.router, prefix="/api")
