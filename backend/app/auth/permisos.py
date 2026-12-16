"""Único lugar donde se define a qué módulos accede cada rol.

Se usa para armar el menú (/api/auth/me) y para proteger los endpoints. Para
habilitar un módulo, cambia `disponible` y agrega o ajusta sus accesos aquí.
"""

from dataclasses import dataclass
from enum import StrEnum

from app.models.enums import CodigoRol


class Acceso(StrEnum):
    LECTURA = "LECTURA"
    EDICION = "EDICION"


class AlcancePuntos(StrEnum):
    TODOS = "TODOS"  # Todas las personas
    EQUIPO = "EQUIPO"  # Voluntarios de su comunidad y microproyecto
    COMUNIDAD = "COMUNIDAD"  # Todos en su comunidad, excepto Mesa
    PROPIO = "PROPIO"  # Solo sus puntos


@dataclass(frozen=True)
class Modulo:
    codigo: str
    nombre: str
    descripcion: str
    disponible: bool


MODULOS = (
    Modulo("VOLUNTARIADO", "Voluntariado", "Voluntarios y puntos", disponible=True),
    Modulo("BRIGADAS", "Brigadas", "Minutas y reportes", disponible=False),
    Modulo("PRESUPUESTOS", "Presupuesto", "Cuotas, fondos y control financiero", disponible=True),
    Modulo("FAP", "FAP", "Ventas y bordados", disponible=False),
)

# Lo que no aparece significa "sin acceso". Los accesos de los módulos futuros
# todavía no están definidos por completo; se ajustarán al construirlos.
ACCESOS: dict[CodigoRol, dict[str, Acceso]] = {
    CodigoRol.MESA: {m.codigo: Acceso.EDICION for m in MODULOS},
    # En Presupuesto, LECTURA es «lo propio»: su estado de cuenta, sus comprobantes y
    # reembolsos y, si es responsable, sus fondos (lo decide fondo_responsables, no el rol).
    CodigoRol.COORDINADOR: {
        "VOLUNTARIADO": Acceso.LECTURA,
        "BRIGADAS": Acceso.EDICION,
        "PRESUPUESTOS": Acceso.LECTURA,
    },
    CodigoRol.COORDINADOR_FAP: {
        "VOLUNTARIADO": Acceso.LECTURA,
        "FAP": Acceso.EDICION,
        "PRESUPUESTOS": Acceso.LECTURA,
    },
    CodigoRol.COORDINADOR_COMUNIDAD: {
        "VOLUNTARIADO": Acceso.LECTURA,
        "BRIGADAS": Acceso.LECTURA,
        "PRESUPUESTOS": Acceso.LECTURA,
    },
    CodigoRol.VOLUNTARIADO: {"VOLUNTARIADO": Acceso.LECTURA, "PRESUPUESTOS": Acceso.LECTURA},
}

ALCANCE_PUNTOS: dict[CodigoRol, AlcancePuntos] = {
    CodigoRol.MESA: AlcancePuntos.TODOS,
    CodigoRol.COORDINADOR: AlcancePuntos.EQUIPO,
    CodigoRol.COORDINADOR_FAP: AlcancePuntos.EQUIPO,
    CodigoRol.COORDINADOR_COMUNIDAD: AlcancePuntos.COMUNIDAD,
    CodigoRol.VOLUNTARIADO: AlcancePuntos.PROPIO,
}


def acceso(rol: CodigoRol, modulo: str) -> Acceso | None:
    return ACCESOS[rol].get(modulo)


def puede(rol: CodigoRol, modulo: str, requerido: Acceso) -> bool:
    nivel = acceso(rol, modulo)
    return nivel == Acceso.EDICION or (nivel == Acceso.LECTURA and requerido == Acceso.LECTURA)


def puede_administrar(rol: CodigoRol) -> bool:
    """Cuentas, roles y microproyectos."""
    return rol == CodigoRol.MESA


def puede_administrar_finanzas(rol: CodigoRol) -> bool:
    """Presupuesto: registrar dinero, aprobar y pagar. Hoy es todo Mesa; si después
    existe un permiso de tesorería, solo cambia esta función (docs/presupuesto/decisiones.md)."""
    return rol == CodigoRol.MESA


def modulo_inicial(rol: CodigoRol) -> str | None:
    """Si el rol accede a un solo módulo, entra directo a él; si no, ve el menú."""
    accesibles = [m.codigo for m in MODULOS if acceso(rol, m.codigo)]
    return accesibles[0] if len(accesibles) == 1 else None
