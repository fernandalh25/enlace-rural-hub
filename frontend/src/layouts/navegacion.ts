import type { Yo } from "@/api/tipos";

export interface Enlace {
  texto: string;
  ruta: string;
  exacto?: boolean;
}

/** Qué pestañas ve cada quien, a partir de lo que devuelve /api/auth/me. */
export function navegacion(yo: Yo): Enlace[] {
  const voluntariado = yo.modulos.find((m) => m.codigo === "VOLUNTARIADO");
  const enlaces: Enlace[] = [];
  if (!yo.modulo_inicial) enlaces.push({ texto: "Inicio", ruta: "/", exacto: true });
  if (voluntariado?.disponible && voluntariado.acceso) {
    if (yo.integrante) enlaces.push({ texto: "Mi progreso", ruta: "/voluntariado/mi-progreso" });
    if (yo.alcance_puntos !== "PROPIO") enlaces.push({ texto: "Integrantes", ruta: "/voluntariado/integrantes" });
    if (voluntariado.acceso === "EDICION") enlaces.push({ texto: "Registrar actividad", ruta: "/voluntariado/registrar" });
  }
  return enlaces;
}
