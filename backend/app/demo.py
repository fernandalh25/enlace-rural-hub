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
    ComunidadMicroproyecto,
    CorteImportado,
    Fondo,
    FondoPeriodo,
    GastoOperativoConfig,
    Importacion,
    Integrante,
    IntegranteMicroproyecto,
    IntegrantePeriodo,
    IntegranteRol,
    Microproyecto,
    MovimientoPuntos,
    Periodo,
    PlanTransporte,
    PresupuestoSemestral,
    Rol,
    TarifaTransporte,
    Usuario,
    VencimientoCuota,
)
from app.models.enums import ClaseMovimiento, CodigoRol, CodigoTipo, OrigenSaldo
from app.services import cobranza, fondos, recaudacion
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
    _presupuesto(session, o26, ids, mesa_usuario)
    return cuentas


# Presupuesto ficticio de O26: cifras redondas inventadas, sin relación con las reales.
PARCIALIDADES = [(date(2026, 8, 31), "500"), (date(2026, 9, 21), "500"),
                 (date(2026, 10, 12), "500"), (date(2026, 11, 2), "500")]  # fmt: skip
TARIFAS = {"Huehuetlilla": ("6000", "9500"), "Plomosas": ("5000", "8000"),
           "Saucillo": ("5000", "8000")}  # fmt: skip
# Pagos de caja: (persona, monto, fecha). El primero deja saldo a favor.
PAGOS = [
    ("Voluntario Demo A", "2100", date(2026, 9, 1)),
    ("Voluntario Demo B", "1000", date(2026, 9, 20)),
    ("Voluntario Demo C", "500", date(2026, 9, 2)),
    ("Coordinador Demo", "1500", date(2026, 10, 10)),
    ("Voluntario Demo D", "500", date(2026, 8, 30)),
]


def _presupuesto(session: Session, o26: Periodo, ids: dict[str, int], usuario_id: int) -> None:
    comunidades = dict(session.execute(select(Comunidad.nombre, Comunidad.id)).all())
    session.add(PresupuestoSemestral(periodo_id=o26.id, cuota_total=D("2000"),
                                     num_parcialidades=len(PARCIALIDADES), cupo_minimo=6,
                                     capacidad_habitual=13))  # fmt: skip
    session.flush()
    for numero, (fecha, monto) in enumerate(PARCIALIDADES, 1):
        session.add(VencimientoCuota(periodo_id=o26.id, numero=numero, fecha_limite=fecha,
                                     monto=D(monto)))  # fmt: skip
    for nombre, (simple, doble) in TARIFAS.items():
        for tipo, monto, cantidad in (("SIMPLE", simple, 4), ("DOBLE", doble, 2)):
            datos = {"periodo_id": o26.id, "comunidad_id": comunidades[nombre],
                     "tipo_brigada": tipo, "plazas": 13}  # fmt: skip
            session.add(TarifaTransporte(**datos, monto=D(monto), incluye_iva=True))
            session.add(PlanTransporte(**datos, cantidad=cantidad))
    session.add(GastoOperativoConfig(periodo_id=o26.id, codigo="SERVIDOR",
                                     concepto="Servidor (demo)", periodicidad="MENSUAL",
                                     costo_unitario=D("500"), cantidad_semestre=D("6")))  # fmt: skip

    # Un fondo general por comunidad y uno por microproyecto activo en ella.
    combinaciones = [(c, None) for c in comunidades.values()] + list(
        session.execute(
            select(ComunidadMicroproyecto.comunidad_id, ComunidadMicroproyecto.microproyecto_id)
            .where(ComunidadMicroproyecto.activo)
        )
    )
    fondo_de: dict[tuple[int, int | None], tuple[int, int]] = {}
    for comunidad_id, mp_id in combinaciones:
        fondo = Fondo(comunidad_id=comunidad_id, microproyecto_id=mp_id,
                      tipo="GENERAL" if mp_id is None else "MICROPROYECTO")  # fmt: skip
        session.add(fondo)
        session.flush()
        periodo = FondoPeriodo(fondo_id=fondo.id, periodo_id=o26.id,
                               asignacion_nueva=D("3000" if mp_id is None else "1500"))
        session.add(periodo)
        session.flush()
        fondo_de[(comunidad_id, mp_id)] = (fondo.id, periodo.id)
    session.flush()

    # Responsables como los propone la carga: coordinación de comunidad, el general;
    # coordinación y coordinación FAP, el de su microproyecto.
    mp = dict(session.execute(select(Microproyecto.codigo, Microproyecto.id)).all())
    responsables = [("Coordinador Demo", "Plomosas", "FAP"),
                    ("Coordinación FAP Demo", "Huehuetlilla", "FAP"),
                    ("Coordinación Comunidad Demo", "Plomosas", None)]  # fmt: skip
    for persona, comunidad, codigo in responsables:
        clave = (comunidades[comunidad], mp[codigo] if codigo else None)
        fondos.asignar_responsable(session, fondo_de[clave][0], ids[persona], usuario_id=usuario_id)

    # Cuotas: ordinaria a todas las personas con cuenta y a A-F; Demo E, de $0 con motivo.
    personas = [n for n, *_ in PERSONAS if n != "Voluntario Demo E"]
    cuotas = [cobranza.CuotaNueva(ids[n], "ORDINARIA") for n in personas]
    cuotas.append(cobranza.CuotaNueva(ids["Voluntario Demo E"], "CUOTA_CERO", None,
                                      "Beca de la Mesa (demo)"))  # fmt: skip
    cobranza.asignar_cuotas(session, "O26", cuotas, usuario_id=usuario_id)
    for persona, monto, fecha in PAGOS:
        cobranza.registrar_pago(session, integrante_id=ids[persona], monto=D(monto), fecha=fecha,
                                referencia=None, nota="Pago ficticio", usuario_id=usuario_id)  # fmt: skip

    # Efectivo para el fondo del coordinador, una rifa y un donativo.
    fondo_fap = fondo_de[(comunidades["Plomosas"], mp["FAP"])][1]
    fondos.mover_custodia(session, tipo="ENTREGA", fondo_periodo_id=fondo_fap,
                          custodio_id=ids["Coordinador Demo"], monto=D("800"),
                          fecha=date(2026, 10, 11), referencia=None, nota="Entrega ficticia",
                          usuario_id=usuario_id)  # fmt: skip
    rifa = recaudacion.crear_rifa(session, "O26", {
        "codigo": "R1", "nombre": "Rifa de otoño (demo)", "boletos_por_integrante": 10,
        "precio_boleto": D("50"), "fecha_limite": date(2026, 11, 30),
        "meta_recaudacion": D("5000")}, usuario_id=usuario_id)  # fmt: skip
    rifa.estado = "PUBLICADA"
    participaciones = recaudacion.asignar_participaciones(
        session, rifa.id, [ids[n] for n in personas], usuario_id=usuario_id
    )
    recaudacion.registrar_entrega_rifa(session, participaciones[0].id, boletos=10, monto=None,
                                       fecha=date(2026, 10, 20), referencia=None,
                                       usuario_id=usuario_id)  # fmt: skip
    recaudacion.registrar_ingreso(session, "O26", tipo="DONATIVO", monto=D("1000"),
                                  fecha=date(2026, 10, 5), descripcion="Donativo ficticio",
                                  referencia=None, usuario_id=usuario_id)  # fmt: skip
    cobranza.confirmar_reglas(session)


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
