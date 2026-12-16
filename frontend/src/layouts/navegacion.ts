import type { Yo } from "@/api/tipos";

export interface Enlace {
  texto: string;
  ruta: string;
  exacto?: boolean;
}

export type ModuloActivo = "VOLUNTARIADO" | "PRESUPUESTOS";

/** El módulo de la pantalla actual, por su ruta. */
export const moduloDeRuta = (ruta: string): ModuloActivo => (ruta.startsWith("/presupuesto") ? "PRESUPUESTOS" : "VOLUNTARIADO");

/** Qué pestañas ve cada quien, a partir de lo que devuelve /api/auth/me. */
export function navegacion(yo: Yo, modulo: ModuloActivo = "VOLUNTARIADO", opciones: { fondosACargo?: number } = {}): Enlace[] {
  const enlaces: Enlace[] = [];
  if (!yo.modulo_inicial) enlaces.push({ texto: "Inicio", ruta: "/", exacto: true });
  if (modulo === "PRESUPUESTOS") {
    const presupuesto = yo.modulos.find((m) => m.codigo === "PRESUPUESTOS");
    if (!presupuesto?.disponible || !presupuesto.acceso) return enlaces;
    if (presupuesto.acceso === "EDICION") {
      enlaces.push(
        { texto: "Tablero", ruta: "/presupuesto/tablero" },
        { texto: "Planeación", ruta: "/presupuesto/planeacion" },
        { texto: "Cobranza", ruta: "/presupuesto/cobranza" },
        { texto: "Aprobaciones", ruta: "/presupuesto/aprobaciones" },
        { texto: "Brigadas", ruta: "/presupuesto/brigadas" },
        { texto: "Fondos", ruta: "/presupuesto/fondos" },
        { texto: "Gastos", ruta: "/presupuesto/gastos" },
        { texto: "Recaudación", ruta: "/presupuesto/recaudacion" },
        { texto: "Caja", ruta: "/presupuesto/caja" },
      );
      return enlaces;
    }
    if (opciones.fondosACargo) enlaces.push({ texto: "Mis fondos", ruta: "/presupuesto/mis-fondos" });
    if (yo.integrante) enlaces.push({ texto: "Mi cuenta", ruta: "/presupuesto/mi-cuenta" }, { texto: "Reembolsos", ruta: "/presupuesto/reembolsos" });
    return enlaces;
  }
  const voluntariado = yo.modulos.find((m) => m.codigo === "VOLUNTARIADO");
  if (voluntariado?.disponible && voluntariado.acceso) {
    if (yo.integrante) enlaces.push({ texto: "Mi progreso", ruta: "/voluntariado/mi-progreso" });
    if (yo.alcance_puntos !== "PROPIO") enlaces.push({ texto: "Integrantes", ruta: "/voluntariado/integrantes" });
    if (voluntariado.acceso === "EDICION") enlaces.push({ texto: "Registrar actividad", ruta: "/voluntariado/registrar" });
  }
  return enlaces;
}
