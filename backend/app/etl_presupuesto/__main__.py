"""Uso (normalmente desde scripts/importar_presupuesto.sh):

    python -m app.etl_presupuesto --archivo - [--aplicar] [--actualizar] < presupuesto.xlsx

Sin --aplicar solo revisa (dry-run) y no escribe nada. --actualizar permite cambiar un
presupuesto que ya está en borrador; uno aprobado nunca se modifica desde aquí.
"""

import argparse
import sys

from app.db.session import nueva_sesion
from app.etl_presupuesto.carga import Revision, aplicar, registrar_fallida, revisar

ETIQUETAS = {
    "transporte_simple": "Transporte, brigadas simples",
    "transporte_doble": "Transporte, brigadas dobles",
    "operacion": "Gastos operativos",
    "fondos_generales": "Fondos generales",
    "fondos_microproyecto": "Fondos de microproyecto",
    "total_planeado": "TOTAL PLANEADO",
    "ingreso_objetivo_por_integrante": "Ingreso objetivo por integrante (cuota + rifas)",
}


def _imprimir(revision: Revision) -> None:
    print(f"Periodo: {revision.periodo_codigo or '—'}")
    print(f"SHA-256 del archivo: {revision.checksum}")
    if revision.conteos:
        print("Renglones por hoja:")
        for hoja, n in revision.conteos.items():
            print(f"  {hoja:<22} {n}")
    if revision.ignoradas:
        print(f"Hojas de referencia que no se cargan: {', '.join(revision.ignoradas)}")
    if revision.reconciliacion:
        print("\nPresupuesto reconciliado (MXN):")
        for llave, valor in revision.reconciliacion.items():
            print(f"  {ETIQUETAS[llave]:<48} {valor:>14,.2f}")
    if revision.valida:
        print(f"\nResultado esperado: {revision.resultado}")
        for cambio in revision.cambios:
            print(f"  - {cambio}")
    if revision.responsables:
        print("\nResponsables iniciales propuestos (por su cargo actual):")
        for llave, integrante_id, rol in revision.responsables:
            print(f"  {revision.etiqueta_fondo(llave):<22} integrante {integrante_id:<5} {rol}")

    for titulo, mensajes in (("ERRORES", revision.errores), ("Advertencias", revision.advertencias)):
        print(f"\n{titulo} ({len(mensajes)}):")
        for mensaje in mensajes:
            print(f"  - {mensaje}")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.etl_presupuesto")
    parser.add_argument("--archivo", required=True, help="Ruta del .xlsx, o - para stdin")
    parser.add_argument("--aplicar", action="store_true", help="Guarda en la base")
    parser.add_argument(
        "--actualizar", action="store_true", help="Permite cambiar un presupuesto en borrador"
    )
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
        revision = revisar(session, datos, actualizar=args.actualizar)
        _imprimir(revision)
        if not args.aplicar:
            print("\nSolo fue una revisión: no se guardó nada.")
            return 0 if revision.valida else 1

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
                print(f"\nImportación {importacion.id} COMPLETADA: {revision.resultado}.")
                return 0

    with nueva_sesion() as session:
        registrar_fallida(session, revision, origen=args.origen, motivo=motivo)
        session.commit()
    print(f"\nNo se guardó nada. {motivo}.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
