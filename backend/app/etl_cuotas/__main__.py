"""Uso (normalmente desde scripts/importar_cuotas.sh):

    python -m app.etl_cuotas --archivo - [--aplicar] [--rifas-cumplidas | --sin-rifas] < pagos.xlsx

Sin --aplicar solo revisa y no escribe nada. La historia de un semestre se carga una sola
vez: repetir el mismo archivo no hace nada; otro archivo se rechaza.
"""

import argparse
import sys

from app.db.session import nueva_sesion
from app.etl_cuotas.carga import (
    ETIQUETAS_TOTALES,
    Revision,
    aplicar,
    contar_cargado,
    registrar_fallida,
    revisar,
)


def _imprimir(revision: Revision) -> None:
    print(f"Periodo: {revision.periodo_codigo or '—'}")
    print(f"SHA-256 del archivo: {revision.checksum}")
    if revision.importacion_previa:
        print(f"\nEste archivo ya se cargó (importación {revision.importacion_previa}). Nada que hacer.")
        return
    if revision.conteos:
        print("Renglones por hoja:")
        for hoja, n in revision.conteos.items():
            print(f"  {hoja:<20} {n}")
    if revision.totales:
        print(f"\n{'Totales de control':<36} {'archivo':>12} {'carga':>12}")
        for llave, valor in revision.totales.items():
            archivo = revision.control.get(llave)
            texto = f"{archivo:>12,.2f}" if archivo is not None else f"{'—':>12}"
            print(f"  {ETIQUETAS_TOTALES[llave]:<34} {texto} {valor:>12,.2f}")
        print("Estados: " + ", ".join(f"{k} {v}" for k, v in revision.estados.items()))
    if revision.rifas:
        decision = {
            "cumplidas": "cumplimiento histórico (sin ingresos ni adeudos)",
            "sin": "no se registra nada",
            None: "sin decidir",
        }[revision.decision_rifas]
        print(f"Rifas del semestre: {', '.join(c for _, c, _ in revision.rifas)} → {decision}")
    for titulo, mensajes in (("ERRORES", revision.errores), ("Advertencias", revision.advertencias)):
        print(f"\n{titulo} ({len(mensajes)}):")
        for mensaje in mensajes:
            print(f"  - {mensaje}")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.etl_cuotas")
    parser.add_argument("--archivo", required=True, help="Ruta del .xlsx, o - para stdin")
    parser.add_argument("--aplicar", action="store_true", help="Guarda en la base")
    rifas = parser.add_mutually_exclusive_group()
    rifas.add_argument(
        "--rifas-cumplidas", action="store_const", const="cumplidas", dest="rifas",
        help="Da por cumplido el compromiso de rifa de cada persona cargada (sin ingresos)",
    )  # fmt: skip
    rifas.add_argument("--sin-rifas", action="store_const", const="sin", dest="rifas")
    parser.add_argument("--origen", default="archivo-local", help="Se guarda en commit_sha")
    args = parser.parse_args()
    if len(args.origen) > 64:
        parser.error("--origen admite hasta 64 caracteres")

    if args.archivo == "-":
        datos = sys.stdin.buffer.read()
    else:
        with open(args.archivo, "rb") as archivo:
            datos = archivo.read()

    with nueva_sesion() as session:
        revision = revisar(session, datos, rifas=args.rifas)
        _imprimir(revision)
        if not args.aplicar:
            print("\nSolo fue una revisión: no se guardó nada.")
            return 0 if revision.valida else 1
        if revision.valida and revision.importacion_previa:
            return 0

        if not revision.valida:
            motivo = "La revisión encontró errores"
        else:
            try:
                importacion = aplicar(session, revision, origen=args.origen)
                session.commit()
            except Exception as exc:
                session.rollback()
                motivo = f"Error al guardar: {type(exc).__name__}"
                print(f"\n{motivo}: {exc}", file=sys.stderr)
            else:
                assert importacion is not None
                print(f"\nImportación {importacion.id} COMPLETADA. Filas creadas:")
                for tabla, n in contar_cargado(session, importacion.id).items():
                    print(f"  {tabla:<22} {n}")
                return 0

    with nueva_sesion() as session:
        registrar_fallida(session, revision, origen=args.origen, motivo=motivo)
        session.commit()
    print(f"\nNo se guardó nada. {motivo}.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
