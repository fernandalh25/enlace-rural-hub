"""Comandos administrativos. Se ejecutan con:

    docker compose run --rm herramientas python -m app.admin crear-administracion \
        --email persona@correo.com
    docker compose run --rm herramientas python -m app.admin crear-mesa \
        --integrante-id 12 --email persona@correo.com
    docker compose run --rm herramientas python -m app.admin fijar-corte \
        --periodo O26 --fecha 2026-12-01
    docker compose run --rm herramientas python -m app.admin cerrar-periodo --periodo O26
    docker compose run --rm herramientas python -m app.admin configurar-cuota \
        --periodo O26 --cuota 2401 --parcialidades 600,600,600,601 \
        [--fechas 2026-08-31,...] [--motivo "..."] [--aplicar]
"""

import argparse
import sys
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.db.session import nueva_sesion
from app.models import IntegranteRol, Rol
from app.models.enums import CodigoRol
from app.services.cuentas import crear_administracion, crear_cuenta
from app.services.errores import ConflictoError, NoEncontradoError, ReglaDeNegocioError
from app.services.integrantes import cambiar_rol
from app.services.periodos import cerrar_periodo, fijar_corte
from app.services.presupuesto import bloquear_presupuesto, configurar_cuota, proyeccion_cuotas
from app.services.proyeccion import parcialidades_vigentes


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


def cerrar(codigo: str) -> None:
    with nueva_sesion() as session:
        cerrar_periodo(session, codigo.upper(), usuario_id=None)
        session.commit()
    print(f"{codigo.upper()} quedó cerrado. Sus saldos y movimientos se conservan.")


def _dinero(texto: str) -> Decimal:
    try:
        return Decimal(texto.strip())
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"importe no válido: {texto}") from None


def _imprimir_proyeccion(titulo: str, proyeccion: dict[str, object]) -> None:
    print(titulo)
    for clave, valor in proyeccion.items():
        print(f"  {clave.replace('_', ' '):<34} {valor}")


def cuota(
    codigo: str,
    total: Decimal,
    montos: list[Decimal],
    aplicar: bool,
    *,
    fechas: list[date] | None = None,
    motivo: str | None = None,
) -> None:
    """Sin --aplicar solo muestra el cambio; con --aplicar lo guarda y lo audita.

    Sin --fechas se conservan las fechas vigentes (el número de montos debe coincidir).
    Las obligaciones ya generadas no cambian: el resultado dice cuántas hay.
    """
    codigo = codigo.upper()
    with nueva_sesion() as session:
        periodo_id = bloquear_presupuesto(session, codigo).periodo_id
        if fechas is None:
            fechas = [v.fecha_limite for v in parcialidades_vigentes(session, periodo_id)]
        if len(fechas) != len(montos):
            raise ReglaDeNegocioError(
                f"Hay {len(fechas)} fechas y {len(montos)} montos; indica --fechas con "
                "una fecha por parcialidad"
            )
        _imprimir_proyeccion("Antes:", proyeccion_cuotas(session, periodo_id))
        resultado = configurar_cuota(
            session, codigo, total, list(zip(fechas, montos, strict=True)),
            motivo=motivo, usuario_id=None,
        )
        _imprimir_proyeccion("Después:", proyeccion_cuotas(session, periodo_id))
        for advertencia in resultado.advertencias:
            print(f"Advertencia: {advertencia}")
        if resultado.revision is not None:
            print(f"Revisión extraordinaria {resultado.revision.numero}: {motivo}")
        if aplicar:
            session.commit()
            print(f"{codigo}: cuota de {total} en {len(montos)} parcialidades. Auditado.")
        else:
            session.rollback()
            print("Revisión: no se guardó nada. Para guardar, repite con --aplicar.")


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
    cie = comandos.add_parser("cerrar-periodo", help="Cierra un semestre sin abrir otro")
    cie.add_argument("--periodo", required=True)
    cuo = comandos.add_parser(
        "configurar-cuota", help="Cuota ordinaria y parcialidades de un semestre"
    )
    cuo.add_argument("--periodo", required=True)
    cuo.add_argument("--cuota", type=_dinero, required=True)
    cuo.add_argument(
        "--parcialidades",
        type=lambda s: [_dinero(x) for x in s.split(",")],
        required=True,
        help="Montos separados por comas, en el orden de los vencimientos",
    )
    cuo.add_argument(
        "--fechas",
        type=lambda s: [date.fromisoformat(x.strip()) for x in s.split(",")],
        help="Fechas límite separadas por comas; sin ellas se conservan las vigentes",
    )
    cuo.add_argument(
        "--motivo", help="Obligatorio si el presupuesto está aprobado o ya hay cuotas asignadas"
    )
    cuo.add_argument("--aplicar", action="store_true")
    args = parser.parse_args()
    try:
        if args.comando == "crear-administracion":
            administracion(args.email)
        elif args.comando == "crear-mesa":
            crear_mesa(args.integrante_id, args.email)
        elif args.comando == "cerrar-periodo":
            cerrar(args.periodo)
        elif args.comando == "configurar-cuota":
            cuota(
                args.periodo, args.cuota, args.parcialidades, args.aplicar,
                fechas=args.fechas, motivo=args.motivo,
            )
        else:
            corte(args.periodo, args.fecha)
    except (ConflictoError, NoEncontradoError, ReglaDeNegocioError) as error:
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
