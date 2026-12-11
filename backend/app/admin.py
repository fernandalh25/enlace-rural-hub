"""Comandos administrativos. Se ejecutan con:

    docker compose run --rm herramientas python -m app.admin crear-administracion \
        --email persona@correo.com
    docker compose run --rm herramientas python -m app.admin crear-mesa \
        --integrante-id 12 --email persona@correo.com
    docker compose run --rm herramientas python -m app.admin fijar-corte \
        --periodo O26 --fecha 2026-12-01
"""

import argparse
import sys
from datetime import date

from sqlalchemy import select

from app.db.session import nueva_sesion
from app.models import IntegranteRol, Rol
from app.models.enums import CodigoRol
from app.services.cuentas import crear_administracion, crear_cuenta
from app.services.errores import ConflictoError, NoEncontradoError, ReglaDeNegocioError
from app.services.integrantes import cambiar_rol
from app.services.periodos import fijar_corte


def crear_mesa(integrante_id: int, email: str) -> None:
    """Asigna el rol Mesa a una persona registrada y le crea una cuenta."""
    with nueva_sesion() as session:
        rol = session.scalar(
            select(Rol.codigo)
            .join(IntegranteRol, IntegranteRol.rol_id == Rol.id)
            .where(IntegranteRol.integrante_id == integrante_id, IntegranteRol.hasta.is_(None))
        )
        if rol is None:
            raise NoEncontradoError("La persona no existe")
        _, temporal = crear_cuenta(session, integrante_id, email, usuario_id=None)
        if rol != CodigoRol.MESA:
            cambiar_rol(session, integrante_id, CodigoRol.MESA, usuario_id=None)
        session.commit()
    print(f"Cuenta de Mesa creada para {email}.")
    print(f"Contraseña temporal (se muestra solo esta vez): {temporal}")


def administracion(email: str) -> None:
    with nueva_sesion() as session:
        _, temporal = crear_administracion(session, email)
        session.commit()
    print(f"Cuenta de administración creada para {email}.")
    print(f"Contraseña temporal (se muestra solo esta vez): {temporal}")


def corte(codigo: str, fecha: date) -> None:
    with nueva_sesion() as session:
        fijar_corte(session, codigo.upper(), fecha, usuario_id=None)
        session.commit()
    print(f"{codigo.upper()}: solo se podrán registrar actividades posteriores al {fecha:%d/%m/%Y}.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.admin")
    comandos = parser.add_subparsers(dest="comando", required=True)
    adm = comandos.add_parser(
        "crear-administracion", help="Cuenta con permisos de Mesa que no es una persona"
    )
    adm.add_argument("--email", required=True)
    mesa = comandos.add_parser("crear-mesa", help="Da rol de Mesa y cuenta a una persona")
    mesa.add_argument("--integrante-id", type=int, required=True)
    mesa.add_argument("--email", required=True)
    cor = comandos.add_parser("fijar-corte", help="Fecha hasta la que llega la carga")
    cor.add_argument("--periodo", required=True)
    cor.add_argument("--fecha", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    try:
        if args.comando == "crear-administracion":
            administracion(args.email)
        elif args.comando == "crear-mesa":
            crear_mesa(args.integrante_id, args.email)
        else:
            corte(args.periodo, args.fecha)
    except (ConflictoError, NoEncontradoError, ReglaDeNegocioError) as error:
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
