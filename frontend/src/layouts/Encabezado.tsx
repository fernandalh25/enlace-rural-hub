import * as Menu from "@radix-ui/react-dropdown-menu";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, KeyRound, LogOut, UserRound } from "lucide-react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { NOMBRE_ROL } from "@/api/tipos";
import { useSesion, useYo } from "@/auth/sesion";
import { Marca } from "@/components/marca";
import { consultas } from "@/modules/presupuesto/api";
import { catalogosQuery } from "@/modules/voluntariado/services/consultas";
import { cn } from "@/utils/cn";
import { moduloDeRuta, navegacion } from "./navegacion";

export function Encabezado() {
  const yo = useYo();
  const { cerrarSesion } = useSesion();
  const navegar = useNavigate();
  const { data: catalogos } = useQuery(catalogosQuery());
  const modulo = moduloDeRuta(useLocation().pathname);
  const presupuesto = yo.modulos.find((m) => m.codigo === "PRESUPUESTOS");
  // Solo quien no es Mesa necesita saber si tiene fondos a cargo (para la pestaña «Mis fondos»).
  const { data: finanzas } = useQuery({
    ...consultas.yo(),
    enabled: modulo === "PRESUPUESTOS" && !!presupuesto?.acceso && presupuesto.acceso !== "EDICION",
  });
  const enlaces = navegacion(yo, modulo, { fondosACargo: finanzas?.fondos_a_cargo });
  const nombre = yo.es_administracion ? "Administración del sistema" : (yo.integrante?.nombre ?? yo.email);
  const detalle = [yo.es_administracion ? null : NOMBRE_ROL[yo.rol], yo.integrante?.comunidad]
    .filter(Boolean)
    .join(" · ");

  return (
    <header className="bg-bosque text-crema">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-6 py-4">
        <Link to="/" aria-label="Enlace Rural Hub, inicio">
          <Marca />
        </Link>
        <div className="flex items-center gap-4">
          {catalogos?.periodo_abierto && (
            <span className="hidden rounded-full bg-crema/10 px-3 py-1 text-xs sm:inline">
              Periodo {catalogos.periodo_abierto}
            </span>
          )}
          <Menu.Root>
            <Menu.Trigger className="flex cursor-pointer items-center gap-3 rounded-lg px-2 py-1 text-left hover:bg-crema/10">
              <span className="hidden flex-col items-end sm:flex">
                <span className="text-sm font-medium">{nombre}</span>
                {detalle && <span className="text-xs text-crema/75">{detalle}</span>}
              </span>
              <span className="grid size-9 place-items-center rounded-full bg-olivo">
                <UserRound className="size-4" aria-hidden />
              </span>
              <ChevronDown className="size-4 opacity-70" aria-hidden />
              <span className="sr-only">Menú de la cuenta</span>
            </Menu.Trigger>
            <Menu.Portal>
              <Menu.Content
                align="end"
                sideOffset={8}
                className="z-50 min-w-56 rounded-lg border border-borde bg-superficie p-1 text-sm text-texto shadow-lg"
              >
                <div className="px-3 py-2 sm:hidden">
                  <p className="font-medium">{nombre}</p>
                  {detalle && <p className="text-xs text-tenue">{detalle}</p>}
                </div>
                <Menu.Item
                  className="flex cursor-pointer items-center gap-2 rounded-md px-3 py-2 outline-none data-[highlighted]:bg-destacado"
                  onSelect={() => navegar("/cambiar-contrasena")}
                >
                  <KeyRound className="size-4" aria-hidden /> Cambiar contraseña
                </Menu.Item>
                <Menu.Separator className="my-1 h-px bg-borde" />
                <Menu.Item
                  className="flex cursor-pointer items-center gap-2 rounded-md px-3 py-2 text-error outline-none data-[highlighted]:bg-error-fondo"
                  onSelect={() => {
                    cerrarSesion();
                    navegar("/entrar", { replace: true });
                  }}
                >
                  <LogOut className="size-4" aria-hidden /> Cerrar sesión
                </Menu.Item>
              </Menu.Content>
            </Menu.Portal>
          </Menu.Root>
        </div>
      </div>
      {enlaces.length > 1 && (
        <nav aria-label="Principal" className="border-b border-borde/60 bg-superficie">
          <ul className="mx-auto flex max-w-6xl gap-1 overflow-x-auto px-6">
            {enlaces.map((e) => (
              <li key={e.ruta}>
                <NavLink
                  to={e.ruta}
                  end={e.exacto}
                  className={({ isActive }) =>
                    cn(
                      "block border-b-2 px-3 py-3 text-sm whitespace-nowrap",
                      isActive ? "border-bosque font-semibold text-bosque" : "border-transparent text-tenue hover:text-bosque",
                    )
                  }
                >
                  {e.texto}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </header>
  );
}
