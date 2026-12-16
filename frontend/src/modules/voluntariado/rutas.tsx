import { Navigate, Outlet, type RouteObject } from "react-router-dom";
import { RequiereModulo } from "@/auth/guardas";
import { useYo } from "@/auth/sesion";
import { Expediente, MiProgreso } from "./pages/Expediente";
import { Integrantes } from "./pages/Integrantes";
import { RegistrarActividad } from "./pages/RegistrarActividad";

function InicioVoluntariado() {
  const yo = useYo();
  return <Navigate to={yo.alcance_puntos === "PROPIO" ? "mi-progreso" : "integrantes"} replace />;
}

export const rutasVoluntariado: RouteObject = {
  path: "voluntariado",
  element: (
    <RequiereModulo codigo="VOLUNTARIADO">
      <Outlet />
    </RequiereModulo>
  ),
  children: [
    { index: true, element: <InicioVoluntariado /> },
    { path: "mi-progreso", element: <MiProgreso /> },
    { path: "integrantes", element: <Integrantes /> },
    { path: "integrantes/:id", element: <Expediente /> },
    {
      path: "registrar",
      element: (
        <RequiereModulo codigo="VOLUNTARIADO" edicion>
          <RegistrarActividad />
        </RequiereModulo>
      ),
    },
  ],
};
