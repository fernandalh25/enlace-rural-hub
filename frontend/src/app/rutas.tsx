import { createBrowserRouter } from "react-router-dom";
import { RequiereSesion } from "@/auth/guardas";
import { Principal } from "@/layouts/Principal";
import { rutasPresupuesto } from "@/modules/presupuesto/rutas";
import { rutasVoluntariado } from "@/modules/voluntariado/rutas";
import { CambiarContrasena } from "@/pages/CambiarContrasena";
import { Entrar } from "@/pages/Entrar";
import { NoEncontrado } from "@/pages/NoEncontrado";
import { Portal } from "@/pages/Portal";

export const rutas = [
  { path: "/entrar", element: <Entrar /> },
  {
    element: <RequiereSesion />,
    children: [
      { path: "/cambiar-contrasena", element: <CambiarContrasena /> },
      {
        path: "/",
        element: <Principal />,
        children: [
          { index: true, element: <Portal /> },
          rutasVoluntariado,
          rutasPresupuesto,
          // Módulos futuros: agregar aquí sus rutas (ver modules/registry.ts).
          { path: "*", element: <NoEncontrado /> },
        ],
      },
    ],
  },
];

export const router = createBrowserRouter(rutas);
