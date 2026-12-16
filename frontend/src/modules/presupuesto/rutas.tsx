import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Outlet, type RouteObject } from "react-router-dom";
import { RequiereModulo } from "@/auth/guardas";
import { useYo } from "@/auth/sesion";
import { Cargando } from "@/components/ui/estados";
import { consultas } from "./api";

// Las pantallas se cargan al entrar al módulo: Voluntariado no descarga Presupuesto.
const de = <M extends Record<string, unknown>, K extends keyof M>(carga: () => Promise<M>, nombre: K) =>
  lazy(() => carga().then((m) => ({ default: m[nombre] as React.ComponentType })));
const paginas = {
  Aprobaciones: de(() => import("./pages/Aprobaciones"), "Aprobaciones"),
  Gastos: de(() => import("./pages/Aprobaciones"), "Gastos"),
  Brigadas: de(() => import("./pages/Brigadas"), "Brigadas"),
  Caja: de(() => import("./pages/Caja"), "Caja"),
  Cobranza: de(() => import("./pages/Cobranza"), "Cobranza"),
  EstadoCuentaMesa: de(() => import("./pages/Cuentas"), "EstadoCuentaMesa"),
  MiCuenta: de(() => import("./pages/Cuentas"), "MiCuenta"),
  MisReembolsos: de(() => import("./pages/Cuentas"), "MisReembolsos"),
  DetalleFondo: de(() => import("./pages/Fondos"), "DetalleFondo"),
  Fondos: de(() => import("./pages/Fondos"), "Fondos"),
  MisFondos: de(() => import("./pages/Fondos"), "MisFondos"),
  Planeacion: de(() => import("./pages/Planeacion"), "Planeacion"),
  DetalleRifa: de(() => import("./pages/Recaudacion"), "DetalleRifa"),
  Recaudacion: de(() => import("./pages/Recaudacion"), "Recaudacion"),
  Tablero: de(() => import("./pages/Tablero"), "Tablero"),
};
const { Aprobaciones, Gastos, Brigadas, Caja, Cobranza, EstadoCuentaMesa, MiCuenta, MisReembolsos, DetalleFondo, Fondos, MisFondos, Planeacion, DetalleRifa, Recaudacion, Tablero } = paginas;

/** Mesa (acceso de edición) administra Presupuesto. La API vuelve a revisar cada solicitud. */
export const esMesaPresupuesto = (yo: ReturnType<typeof useYo>) =>
  yo.modulos.some((m) => m.codigo === "PRESUPUESTOS" && m.acceso === "EDICION");

function SoloMesa({ children }: { children: ReactNode }) {
  return <RequiereModulo codigo="PRESUPUESTOS" edicion>{children}</RequiereModulo>;
}

function Inicio() {
  const yo = useYo();
  const resumen = useQuery({ ...consultas.yo(), enabled: !esMesaPresupuesto(yo) });
  if (esMesaPresupuesto(yo)) return <Navigate to="tablero" replace />;
  if (resumen.isPending) return <Cargando />;
  if (!yo.integrante) return <Navigate to="/" replace />;
  return <Navigate to={resumen.data?.fondos_a_cargo ? "mis-fondos" : "mi-cuenta"} replace />;
}

/** Fondos a cargo: si no tiene, no hay pantalla que ver. */
function SoloConFondos({ children }: { children: ReactNode }) {
  const resumen = useQuery(consultas.yo());
  if (resumen.isPending) return <Cargando />;
  if (!resumen.data?.fondos_a_cargo && !resumen.data?.administra_finanzas) return <Navigate to="/presupuesto" replace />;
  return <>{children}</>;
}

export const rutasPresupuesto: RouteObject = {
  path: "presupuesto",
  element: (
    <RequiereModulo codigo="PRESUPUESTOS">
      <Suspense fallback={<Cargando />}>
        <Outlet />
      </Suspense>
    </RequiereModulo>
  ),
  children: [
    { index: true, element: <Inicio /> },
    { path: "mi-cuenta", element: <MiCuenta /> },
    { path: "reembolsos", element: <MisReembolsos /> },
    { path: "mis-fondos", element: <SoloConFondos><MisFondos /></SoloConFondos> },
    { path: "mis-fondos/:id", element: <SoloConFondos><DetalleFondo /></SoloConFondos> },
    { path: "tablero", element: <SoloMesa><Tablero /></SoloMesa> },
    { path: "planeacion", element: <SoloMesa><Planeacion /></SoloMesa> },
    { path: "cobranza", element: <SoloMesa><Cobranza /></SoloMesa> },
    { path: "integrantes/:id", element: <SoloMesa><EstadoCuentaMesa /></SoloMesa> },
    { path: "aprobaciones", element: <SoloMesa><Aprobaciones /></SoloMesa> },
    { path: "brigadas", element: <SoloMesa><Brigadas /></SoloMesa> },
    { path: "fondos", element: <SoloMesa><Fondos /></SoloMesa> },
    { path: "fondos/:id", element: <SoloMesa><DetalleFondo /></SoloMesa> },
    { path: "gastos", element: <SoloMesa><Gastos /></SoloMesa> },
    { path: "recaudacion", element: <SoloMesa><Recaudacion /></SoloMesa> },
    { path: "rifas/:id", element: <SoloMesa><DetalleRifa /></SoloMesa> },
    { path: "caja", element: <SoloMesa><Caja /></SoloMesa> },
  ],
};
