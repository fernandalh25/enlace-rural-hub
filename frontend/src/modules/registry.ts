import { HandHeart, MapPinned, Users, Wallet, type LucideIcon } from "lucide-react";

/**
 * Lo que el frontend sabe de cada módulo. Si un módulo está disponible y la persona
 * tiene acceso lo deciden /api/auth/me y backend/app/auth/permisos.py, no este archivo.
 *
 * Para agregar un módulo: crea su carpeta en modules/, regístralo aquí con su `ruta`
 * y agrega sus rutas en app/rutas.tsx.
 */
export interface ModuloFrontend {
  icono: LucideIcon;
  /** Ruta de entrada; vacía si el módulo todavía no tiene pantallas. */
  ruta?: string;
}

export const MODULOS_FRONTEND: Record<string, ModuloFrontend> = {
  VOLUNTARIADO: { icono: Users, ruta: "/voluntariado" },
  BRIGADAS: { icono: MapPinned },
  PRESUPUESTOS: { icono: Wallet, ruta: "/presupuesto" },
  FAP: { icono: HandHeart },
};
