"""Uso (normalmente desde scripts/importar.sh):

    python -m app.importer --archivo - [--aplicar] [--origen archivo-local] < archivo.xlsx

Sin --aplicar solo revisa y no escribe nada. La salida incluye nombres de las
personas con un rol distinto de VOLUNTARIADO: guárdala fuera del repositorio.
"""

import argparse
import sys
from datetime import date

from app.db.session import nueva_sesion
from app.importer.carga import Revision, aplicar, registrar_fallida, revisar


def _imprimir(revision: Revision) -> None:
    reporte = revision.reporte()
    print(f"Periodo abierto: {reporte['periodo'] or '—'}")
    print(f"SHA-256 del archivo: {revision.checksum}")
    print(f"Renglones con datos: {reporte['filas_leidas']}; válidos: {reporte['filas_validas']}")
    for clave in ("por_comunidad", "por_microproyecto", "por_rol"):
        valores = ", ".join(f"{k} {v}" for k, v in sorted(reporte[clave].items()))
        print(f"  {clave.replace('_', ' ').capitalize()}: {valores or '—'}")
    print(f"  Suma de puntos pendientes: {reporte['puntos_pendientes_total']}")

    especiales = sorted(
        (f for f in revision.filas if f.rol != "VOLUNTARIADO"), key=lambda f: (f.rol, f.fila)
    )
    if especiales:
        print("\nRoles distintos de VOLUNTARIADO (revisa que sean correctos):")
        for f in especiales:
            print(f"  {f.rol:<22} {f.referencia:<16} {f.comunidad:<13} {f.microproyecto:<4} {f.nombre}")

    for titulo, mensajes in (("ERRORES", revision.errores), ("Advertencias", revision.advertencias)):
        print(f"\n{titulo} ({len(mensajes)}):")
        for mensaje in mensajes:
            print(f"  - {mensaje}")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.importer")
    parser.add_argument("--archivo", required=True, help="Ruta del archivo, o - para stdin")
    parser.add_argument("--aplicar", action="store_true", help="Guarda los datos en la base")
    parser.add_argument("--origen", default="archivo-local", help="Se guarda en commit_sha")
    parser.add_argument(
        "--desde",
        type=date.fromisoformat,
        help="Inicio del microproyecto actual (AAAA-MM-DD). Por defecto, el inicio del periodo",
    )
    args = parser.parse_args()
    if len(args.origen) > 64:
        parser.error("--origen admite hasta 64 caracteres")

    if args.archivo == "-":
        datos = sys.stdin.buffer.read()
    else:
        with open(args.archivo, "rb") as archivo:
            datos = archivo.read()

    with nueva_sesion() as session:
        revision = revisar(session, datos)
        _imprimir(revision)
        if not args.aplicar:
            print("\nSolo fue una revisión: no se guardó nada.")
            return 0 if revision.valida else 1

        if not revision.valida:
            motivo = "La revisión encontró errores"
        else:
            try:
                importacion, altas = aplicar(
                    session, revision, origen=args.origen, fecha=args.desde
                )
                session.commit()
            except Exception as exc:
                session.rollback()
                motivo = f"Error al guardar: {type(exc).__name__}"
                print(f"\n{motivo}: {exc}", file=sys.stderr)
            else:
                print(f"\nImportación {importacion.id} COMPLETADA: {len(altas)} personas.")
                print("Ids asignados (para crear cuentas):")
                for fila, integrante_id in altas:
                    if fila.rol != "VOLUNTARIADO":
                        print(f"  id {integrante_id:<4} {fila.referencia:<16} {fila.rol:<22} {fila.nombre}")
                return 0

    with nueva_sesion() as session:
        registrar_fallida(session, revision, origen=args.origen, motivo=motivo)
        session.commit()
    print(f"\nNo se guardó ninguna persona. {motivo}.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
