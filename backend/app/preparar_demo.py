"""Prepara la base de demo con datos reales para la presentación (scripts/demo.sh).

    python -m app.preparar_demo --periodo O26 --mesa ID --coordinador ID ... \
        [--recursos-complementarios 150000]

En una sola transacción, y solo en una base marcada como demo (`enlace.entorno = 'demo'`):

1. Reabre el periodo (CERRADO → ABIERTO) para poder registrar actividades, puntos, pagos y
   brigadas durante la presentación. En la base original el periodo sigue CERRADO.
2. Crea las cuentas de prueba @demo.invalid (app.cuentas_demo).
3. Crea el supuesto simulado «Recursos complementarios estimados». Solo cambia la
   proyección: no es un ingreso, donativo, pago ni movimiento de caja, y no cambia la
   apertura de caja. Se quita con `activo = false` o borrando la fila de la demo.

Repetirlo no duplica nada ni cambia un supuesto que Mesa ya editó.
"""

import argparse
import sys
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cuentas_demo import CONTRASENA_DEMO, CORREOS, crear_cuentas, es_base_demo
from app.db.session import nueva_sesion
from app.models import Periodo, PresupuestoSemestral, SupuestoProyeccion
from app.models.enums import CodigoRol, EstadoPeriodo
from app.services.auditoria import registrar_auditoria
from app.services.errores import ReglaDeNegocioError

RECURSOS = "RECURSOS_COMPLEMENTARIOS"
NOMBRE_RECURSOS = "Recursos complementarios estimados"
DESCRIPCION_RECURSOS = (
    "Supuesto simulado de la demo. No es dinero recibido, donativo, pago ni movimiento de "
    "caja, y no cambia el saldo inicial."
)
MONTO_RECURSOS = Decimal("150000")


def reabrir_periodo(session: Session, codigo: str) -> str:
    if not es_base_demo(session):
        raise ReglaDeNegocioError("Esta base no está marcada como demo. No se cambió nada.")
    periodo = session.scalar(select(Periodo).where(Periodo.codigo == codigo).with_for_update())
    if periodo is None:
        raise ReglaDeNegocioError(f"No existe el periodo {codigo}")
    if periodo.estado == EstadoPeriodo.ABIERTO:
        return "ya estaba abierto"
    otro = session.scalar(
        select(Periodo.codigo).where(Periodo.estado == EstadoPeriodo.ABIERTO, Periodo.id != periodo.id)
    )
    if otro:
        raise ReglaDeNegocioError(f"{otro} ya está abierto; solo puede haber uno")
    antes = periodo.estado
    periodo.estado = EstadoPeriodo.ABIERTO
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=None,
        accion="REABRIR_PERIODO_DEMO",
        entidad="periodos",
        entidad_id=periodo.id,
        antes={"estado": antes},
        despues={"estado": EstadoPeriodo.ABIERTO.value, "motivo": "Presentación en la demo"},
    )
    return f"{antes.lower()} → abierto"


def crear_supuesto_recursos(session: Session, codigo: str, monto: Decimal) -> str:
    if not es_base_demo(session):
        raise ReglaDeNegocioError("Esta base no está marcada como demo. No se cambió nada.")
    periodo_id = session.scalar(
        select(PresupuestoSemestral.periodo_id)
        .join(Periodo, Periodo.id == PresupuestoSemestral.periodo_id)
        .where(Periodo.codigo == codigo)
    )
    if periodo_id is None:
        raise ReglaDeNegocioError(f"{codigo} no tiene presupuesto")
    existente = session.scalar(
        select(SupuestoProyeccion).where(
            SupuestoProyeccion.periodo_id == periodo_id, SupuestoProyeccion.codigo == RECURSOS
        )
    )
    if existente is not None:
        return f"ya existía ({existente.monto}, {'activo' if existente.activo else 'inactivo'})"
    supuesto = SupuestoProyeccion(
        periodo_id=periodo_id,
        codigo=RECURSOS,
        nombre=NOMBRE_RECURSOS,
        descripcion=DESCRIPCION_RECURSOS,
        monto=monto,
        simulado=True,
    )
    session.add(supuesto)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=None,
        accion="CREAR_SUPUESTO_DEMO",
        entidad="supuestos_proyeccion",
        entidad_id=supuesto.id,
        despues={"codigo": RECURSOS, "monto": str(monto), "simulado": True},
    )
    return f"creado ({monto})"


def preparar(
    session: Session, codigo: str, asignacion: dict[CodigoRol, int], monto: Decimal
) -> dict[str, object]:
    if not es_base_demo(session):
        raise ReglaDeNegocioError("Esta base no está marcada como demo. No se cambió nada.")
    return {
        "periodo": reabrir_periodo(session, codigo),
        "cuentas": crear_cuentas(session, asignacion) if asignacion else [],
        "supuesto": crear_supuesto_recursos(session, codigo, monto),
    }


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.preparar_demo")
    parser.add_argument("--periodo", required=True)
    parser.add_argument("--recursos-complementarios", type=Decimal, default=MONTO_RECURSOS)
    for rol, prefijo in CORREOS.items():
        parser.add_argument(f"--{prefijo.replace('.', '-')}", dest=rol.value, type=int)
    args = vars(parser.parse_args())
    codigo = args.pop("periodo").upper()
    monto = args.pop("recursos_complementarios")
    asignacion = {CodigoRol(rol): id_ for rol, id_ in args.items() if id_ is not None}
    try:
        with nueva_sesion() as session:
            resultado = preparar(session, codigo, asignacion, monto)
            session.commit()
    except ReglaDeNegocioError as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    print(f"Periodo {codigo}: {resultado['periodo']}")
    print(f"Supuesto «{NOMBRE_RECURSOS}» (simulado): {resultado['supuesto']}")
    if resultado["cuentas"]:
        print(f"Cuentas de prueba (contraseña: {CONTRASENA_DEMO}):")
        for email, estado in resultado["cuentas"]:
            print(f"  {email:<32} {estado}")
    else:
        print("Aviso: no se indicaron personas; no se crearon cuentas de prueba.")


if __name__ == "__main__":
    main()
