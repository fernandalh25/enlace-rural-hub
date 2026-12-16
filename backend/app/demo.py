"""Datos FICTICIOS para probar el frontend. Se borran con scripts/limpiar_demo.sh.

    docker compose run --rm herramientas python -m app.demo

Las cuentas terminan en @demo.invalid y todas usan la contraseña CONTRASENA_DEMO.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal as D

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.seguridad import hash_password
from app.db.session import nueva_sesion
from app.models import (
    Comunidad,
    CorteImportado,
    Importacion,
    Integrante,
    IntegranteMicroproyecto,
    IntegrantePeriodo,
    IntegranteRol,
    Microproyecto,
    MovimientoPuntos,
    Periodo,
    Rol,
    Usuario,
)
from app.models.enums import ClaseMovimiento, CodigoRol, CodigoTipo, OrigenSaldo
from app.services.integrantes import cambiar_rol, crear_integrante, normalizar_nombre
from app.services.lotes import ElementoLote, registrar_lote
from app.services.puntuacion import revertir

DOMINIO_DEMO = "demo.invalid"
CONTRASENA_DEMO = "demo-enlace-2026"
COMMIT_DEMO = "DEMO"
INGRESO = date(2026, 8, 10)

# nombre, comunidad, microproyecto, rol, correo (o None). Todas las combinaciones
# comunidad-microproyecto existen en comunidad_microproyectos (migración 0006).
PERSONAS = [
    ("Mesa Demo", "Plomosas", "DIA", CodigoRol.MESA, "mesa"),
    ("Coordinador Demo", "Plomosas", "FAP", CodigoRol.COORDINADOR, "coordinador"),
    ("Coordinación FAP Demo", "Huehuetlilla", "FAP", CodigoRol.COORDINADOR_FAP, "coordinador.fap"),
    (
        "Coordinación Comunidad Demo",
        "Plomosas",
        "TFE",
        CodigoRol.COORDINADOR_COMUNIDAD,
        "coordinador.comunidad",
    ),
    ("Voluntario Demo A", "Plomosas", "FAP", CodigoRol.VOLUNTARIADO, "voluntario"),
    ("Voluntario Demo B", "Plomosas", "FAP", CodigoRol.VOLUNTARIADO, None),
    ("Voluntario Demo C", "Plomosas", "DIA", CodigoRol.VOLUNTARIADO, None),
    ("Voluntario Demo D", "Saucillo", "DIA", CodigoRol.VOLUNTARIADO, None),
    ("Voluntario Demo E", "Saucillo", "PDC", CodigoRol.VOLUNTARIADO, None),
    ("Voluntario Demo F", "Huehuetlilla", "FAP", CodigoRol.VOLUNTARIADO, None),
]

# Personas con historial "importado": inicio, realizados, debes y conteos.
IMPORTADAS = [
    ("Voluntario Demo G", "Plomosas", "FAP", D("16"), D("10.6"), D("5.4"),
     {"simples": 2, "dobles": 2, "recaudaciones": 3, "dias_fase": 8}),
    ("Voluntario Demo H", "Saucillo", "DIA", D("11"), D("11.8"), D("-0.8"),
     {"simples": 1, "dobles": 3, "recaudaciones": 6, "dias_fase": 8}),
    ("Voluntario Demo I", "Huehuetlilla", "PDC", D("16"), D("5.15"), D("10.85"),
     {"dobles": 1, "recaudaciones": 4, "ausencias_simples": 1, "dias_fase": 5}),
]


def _id(session: Session, modelo, columna, valor) -> int:
    return session.scalars(select(modelo.id).where(columna == valor)).one()


def _cuenta(session: Session, integrante_id: int, alias: str) -> int:
    usuario = Usuario(
        integrante_id=integrante_id,
        email=f"{alias}@{DOMINIO_DEMO}",
        password_hash=hash_password(CONTRASENA_DEMO),
        debe_cambiar_password=False,
    )
    session.add(usuario)
    session.flush()
    return usuario.id


def cargar(session: Session) -> list[tuple[str, str]]:
    if session.scalar(select(func.count()).select_from(Integrante)):
        raise SystemExit(
            "La base ya tiene personas. Los datos ficticios solo se cargan en una base vacía."
        )
    o26 = session.scalars(select(Periodo).where(Periodo.codigo == "O26")).one()
    ids: dict[str, int] = {}
    cuentas: list[tuple[str, str]] = []
    mesa_usuario: int | None = None

    for nombre, comunidad, mp, rol, alias in PERSONAS:
        integrante = crear_integrante(
            session,
            nombre=nombre,
            comunidad_id=_id(session, Comunidad, Comunidad.nombre, comunidad),
            microproyecto_id=_id(session, Microproyecto, Microproyecto.codigo, mp),
            periodo_id=o26.id,
            fecha_ingreso=INGRESO,
            usuario_id=mesa_usuario,
        )
        ids[nombre] = integrante.id
        if rol != CodigoRol.VOLUNTARIADO:
            cambiar_rol(session, integrante.id, rol, usuario_id=mesa_usuario)
        if alias:
            usuario_id = _cuenta(session, integrante.id, alias)
            cuentas.append((f"{alias}@{DOMINIO_DEMO}", rol.value))
            if rol == CodigoRol.MESA:
                mesa_usuario = usuario_id

    importacion = Importacion(
        periodo_id=o26.id,
        commit_sha=COMMIT_DEMO,
        checksum_sha256="0" * 64,
        estado="COMPLETADA",
        filas_leidas=len(IMPORTADAS),
        reporte={"demo": True},
    )
    session.add(importacion)
    session.flush()
    voluntariado = _id(session, Rol, Rol.codigo, CodigoRol.VOLUNTARIADO)
    for fila, (nombre, comunidad, mp, inicio, realizados, debes, conteos) in enumerate(
        IMPORTADAS, start=1
    ):
        integrante = Integrante(
            nombre=nombre,
            nombre_normalizado=normalizar_nombre(nombre),
            comunidad_id=_id(session, Comunidad, Comunidad.nombre, comunidad),
        )
        session.add(integrante)
        session.flush()
        ids[nombre] = integrante.id
        inscripcion = IntegrantePeriodo(
            integrante_id=integrante.id,
            periodo_id=o26.id,
            puntos_iniciales=debes,
            origen=OrigenSaldo.IMPORTACION,
        )
        session.add_all(
            [
                IntegranteRol(
                    integrante_id=integrante.id, rol_id=voluntariado, desde=datetime.now(UTC)
                ),
                IntegranteMicroproyecto(
                    integrante_id=integrante.id,
                    microproyecto_id=_id(session, Microproyecto, Microproyecto.codigo, mp),
                    desde=INGRESO,
                ),
                inscripcion,
            ]
        )
        session.flush()
        completos = {
            "simples": 0,
            "dobles": 0,
            "recaudaciones": 0,
            "ausencias_eventos": 0,
            "ausencias_simples": 0,
            "ausencias_dobles": 0,
            "dias_fase": 0,
        } | conteos
        session.add(
            CorteImportado(
                integrante_periodo_id=inscripcion.id,
                importacion_id=importacion.id,
                fila_origen=fila,
                inicio_origen=inicio,
                debes_origen=debes,
                realizados_origen=realizados,
                **completos,
            )
        )
    session.flush()

    assert mesa_usuario is not None

    def lote(descripcion, fecha, elementos):
        registrar_lote(
            session,
            lote_id=uuid.uuid4(),
            descripcion=descripcion,
            clase=ClaseMovimiento.REGISTRO,
            fecha=fecha,
            motivo=None,
            elementos=[ElementoLote(ids[n], t, D(c)) for n, t, c in elementos],
            usuario_id=mesa_usuario,
        )

    lote(
        "Brigada Plomosas (demo)",
        date(2026, 9, 12),
        [
            ("Voluntario Demo A", CodigoTipo.BRIGADA_SIMPLE, 1),
            ("Voluntario Demo B", CodigoTipo.BRIGADA_SIMPLE, 1),
            ("Voluntario Demo G", CodigoTipo.BRIGADA_SIMPLE, 1),
            ("Coordinador Demo", CodigoTipo.BRIGADA_SIMPLE, 1),
            ("Voluntario Demo C", CodigoTipo.AUSENCIA_SIMPLE, 1),
        ],
    )
    lote(
        "Brigada doble Saucillo (demo)",
        date(2026, 10, 3),
        [
            ("Voluntario Demo D", CodigoTipo.BRIGADA_DOBLE, 1),
            ("Voluntario Demo E", CodigoTipo.BRIGADA_DOBLE, 1),
            ("Voluntario Demo H", CodigoTipo.BRIGADA_DOBLE, 1),
            ("Voluntario Demo A", CodigoTipo.BRIGADA_DOBLE, 1),
        ],
    )
    lote(
        "Recaudación (demo)",
        date(2026, 10, 18),
        [
            ("Voluntario Demo A", CodigoTipo.EVENTO_RECAUDACION, 1),
            ("Voluntario Demo F", CodigoTipo.EVENTO_RECAUDACION, 1),
            ("Mesa Demo", CodigoTipo.EVENTO_RECAUDACION, 1),
        ],
    )
    # Un error corregido, para que el historial muestre un reverso.
    inscripcion_e = session.scalars(
        select(IntegrantePeriodo.id).where(
            IntegrantePeriodo.integrante_id == ids["Voluntario Demo E"]
        )
    ).one()
    erroneo = session.scalars(
        select(MovimientoPuntos.id).where(
            MovimientoPuntos.integrante_periodo_id == inscripcion_e
        )
    ).one()
    revertir(session, erroneo, motivo="Se registró por error (demo)", usuario_id=mesa_usuario)
    return cuentas


def main() -> None:
    with nueva_sesion() as session:
        cuentas = cargar(session)
        session.commit()
    print("Datos ficticios cargados. Contraseña de todas las cuentas:", CONTRASENA_DEMO)
    for email, rol in cuentas:
        print(f"  {rol:<22} {email}")
    print("Bórralos antes de la carga real con: scripts/limpiar_demo.sh --confirmar")


if __name__ == "__main__":
    main()
