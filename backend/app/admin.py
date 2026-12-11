"""Comandos administrativos. Se ejecutan con:

    docker compose run --rm herramientas python -m app.admin crear-mesa \
        --integrante-id 12 --email persona@correo.com
"""

import argparse
import sys

from sqlalchemy import select

from app.db.session import nueva_sesion
from app.models import IntegranteRol, Rol
from app.models.enums import CodigoRol
from app.services.cuentas import crear_cuenta
from app.services.errores import ConflictoError, NoEncontradoError, ReglaDeNegocioError
from app.services.integrantes import cambiar_rol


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


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.admin")
    comandos = parser.add_subparsers(dest="comando", required=True)
    mesa = comandos.add_parser("crear-mesa", help="Primera cuenta de Mesa")
    mesa.add_argument("--integrante-id", type=int, required=True)
    mesa.add_argument("--email", required=True)
    args = parser.parse_args()
    try:
        crear_mesa(args.integrante_id, args.email)
    except (ConflictoError, NoEncontradoError, ReglaDeNegocioError) as error:
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
