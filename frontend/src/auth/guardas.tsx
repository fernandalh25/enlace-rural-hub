import type { ReactNode } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { Cargando } from "@/components/ui/estados";
import { useSesion } from "./sesion";

/** Exige sesión. Con contraseña temporal, solo deja ver la pantalla para cambiarla. */
export function RequiereSesion() {
  const { yo, cargando } = useSesion();
  const ubicacion = useLocation();
  if (cargando) return <Cargando texto="Verificando tu sesión…" />;
  if (!yo) return <Navigate to="/entrar" replace state={{ desde: ubicacion.pathname }} />;
  if (yo.debe_cambiar_password && ubicacion.pathname !== "/cambiar-contrasena") {
    return <Navigate to="/cambiar-contrasena" replace />;
  }
  return <Outlet />;
}

/**
 * Oculta una pantalla si /me no da acceso al módulo. Es solo para la navegación:
 * la API vuelve a revisar cada solicitud.
 */
export function RequiereModulo({ codigo, edicion = false, children }: { codigo: string; edicion?: boolean; children: ReactNode }) {
  const { yo } = useSesion();
  const modulo = yo?.modulos.find((m) => m.codigo === codigo);
  const permitido = modulo?.disponible && modulo.acceso && (!edicion || modulo.acceso === "EDICION");
  if (!permitido) return <Navigate to="/" replace />;
  return <>{children}</>;
}
