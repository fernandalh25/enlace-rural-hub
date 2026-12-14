import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Plus, Search, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { NOMBRE_ROL, type CodigoRol, type FiltrosListado } from "@/api/tipos";
import { useYo } from "@/auth/sesion";
import { Boton } from "@/components/ui/boton";
import { Entrada, Seleccion } from "@/components/ui/campo";
import { Cargando, ErrorCarga, Vacio } from "@/components/ui/estados";
import { Tarjeta } from "@/components/ui/tarjeta";
import { puntos } from "@/utils/formato";
import { DialogoAlta } from "../components/Administracion";
import { Saldo } from "../components/Saldo";
import { catalogosQuery, listadoQuery } from "../services/consultas";

const POR_PAGINA = 50;

/** Los filtros viven en la URL: se pueden compartir y sobreviven a "atrás". */
function useFiltros(): [FiltrosListado, (cambios: Partial<FiltrosListado>) => void] {
  const [params, setParams] = useSearchParams();
  const numero = (k: string) => (params.get(k) ? Number(params.get(k)) : undefined);
  const activo = params.get("activo");
  const filtros: FiltrosListado = {
    busqueda: params.get("busqueda") ?? undefined,
    comunidad_id: numero("comunidad_id"),
    microproyecto_id: numero("microproyecto_id"),
    rol: (params.get("rol") as CodigoRol | null) ?? undefined,
    activo: activo === "todos" ? undefined : activo !== "false",
    periodo: params.get("periodo") ?? undefined,
    pagina: numero("pagina") ?? 1,
    por_pagina: POR_PAGINA,
  };
  const cambiar = (cambios: Partial<FiltrosListado> & { activoTexto?: string }) => {
    const siguiente = new URLSearchParams(params);
    for (const [k, v] of Object.entries(cambios)) {
      if (k === "activoTexto") continue;
      if (v === undefined || v === "") siguiente.delete(k);
      else siguiente.set(k, String(v));
    }
    if (cambios.activoTexto !== undefined) {
      if (cambios.activoTexto === "true") siguiente.delete("activo");
      else siguiente.set("activo", cambios.activoTexto);
    }
    if (!("pagina" in cambios)) siguiente.delete("pagina");
    setParams(siguiente, { replace: true });
  };
  return [filtros, cambiar];
}

export function Integrantes() {
  const yo = useYo();
  const [filtros, cambiar] = useFiltros();
  const { data: catalogos } = useQuery(catalogosQuery());
  const listado = useQuery({ ...listadoQuery(filtros), placeholderData: keepPreviousData });
  const [busqueda, setBusqueda] = useState(filtros.busqueda ?? "");
  const [alta, setAlta] = useState(false);

  // Espera a que se deje de escribir antes de consultar.
  useEffect(() => {
    const t = setTimeout(() => {
      if ((filtros.busqueda ?? "") !== busqueda.trim()) cambiar({ busqueda: busqueda.trim() || undefined });
    }, 300);
    return () => clearTimeout(t);
  });

  const puedeRegistrar =
    yo.modulos.some((m) => m.codigo === "VOLUNTARIADO" && m.acceso === "EDICION") && !!catalogos?.periodo_abierto;
  const puedeDarDeAlta = yo.puede_administrar && !!catalogos?.periodo_abierto;
  const datos = listado.data;
  const pagina = filtros.pagina ?? 1;
  const totalPaginas = datos ? Math.max(1, Math.ceil(datos.resumen.personas / POR_PAGINA)) : 1;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold">Nuestra comunidad</h1>
          <p className="mt-1 text-tenue">Consulta los puntos de las personas a tu alcance.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {puedeDarDeAlta && (
            <Boton variante="secundario" onClick={() => setAlta(true)}>
              <UserPlus className="size-4" aria-hidden /> Dar de alta
            </Boton>
          )}
          {puedeRegistrar && (
            <Link to="/voluntariado/registrar">
              <Boton tabIndex={-1}>
                <Plus className="size-4" aria-hidden /> Registrar actividad
              </Boton>
            </Link>
          )}
        </div>
      </div>
      {puedeDarDeAlta && <DialogoAlta abierto={alta} alCambiar={setAlta} />}

      {datos && (
        <div className="grid gap-4 sm:grid-cols-2">
          <Indicador titulo="Integrantes" valor={datos.resumen.personas} />
          <Indicador titulo="Con puntos pendientes" valor={datos.resumen.con_puntos_pendientes} />
        </div>
      )}

      <Tarjeta className="p-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="relative sm:col-span-2 lg:col-span-5">
            <span className="sr-only">Buscar por nombre</span>
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-tenue" aria-hidden />
            <Entrada
              type="search"
              placeholder="Buscar por nombre"
              className="pl-9"
              value={busqueda}
              onChange={(e) => setBusqueda(e.target.value)}
            />
          </label>
          <Filtro etiqueta="Comunidad" valor={filtros.comunidad_id} alCambiar={(v) => cambiar({ comunidad_id: v ? Number(v) : undefined })}>
            <option value="">Todas</option>
            {catalogos?.comunidades.map((c) => (
              <option key={c.id} value={c.id}>{c.nombre}</option>
            ))}
          </Filtro>
          <Filtro etiqueta="Microproyecto" valor={filtros.microproyecto_id} alCambiar={(v) => cambiar({ microproyecto_id: v ? Number(v) : undefined })}>
            <option value="">Todos</option>
            {catalogos?.microproyectos.map((m) => (
              <option key={m.id} value={m.id}>{m.codigo}</option>
            ))}
          </Filtro>
          <Filtro etiqueta="Rol" valor={filtros.rol} alCambiar={(v) => cambiar({ rol: (v || undefined) as CodigoRol | undefined })}>
            <option value="">Todos</option>
            {catalogos?.roles.map((r) => (
              <option key={r.codigo} value={r.codigo}>{NOMBRE_ROL[r.codigo]}</option>
            ))}
          </Filtro>
          <Filtro
            etiqueta="Estado"
            valor={filtros.activo === undefined ? "todos" : String(filtros.activo)}
            alCambiar={(v) => cambiar({ activoTexto: v } as Partial<FiltrosListado>)}
          >
            <option value="true">Activos</option>
            <option value="false">Inactivos</option>
            <option value="todos">Todos</option>
          </Filtro>
          <Filtro etiqueta="Periodo" valor={filtros.periodo} alCambiar={(v) => cambiar({ periodo: v || undefined })}>
            <option value="">{catalogos?.periodo_abierto ? `${catalogos.periodo_abierto} (abierto)` : "Periodo abierto"}</option>
          </Filtro>
        </div>
      </Tarjeta>

      <Tarjeta className="overflow-hidden">
        {listado.isPending ? (
          <Cargando />
        ) : listado.isError ? (
          <div className="p-4"><ErrorCarga error={listado.error} reintentar={() => listado.refetch()} /></div>
        ) : datos!.elementos.length === 0 ? (
          <Vacio titulo="Sin resultados">Prueba con otro nombre o quita algún filtro.</Vacio>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Integrantes y sus puntos en el periodo {datos!.periodo}</caption>
              <thead className="bg-crema text-left text-xs tracking-wide text-tenue uppercase">
                <tr>
                  <th scope="col" className="px-4 py-3 font-medium">Nombre</th>
                  <th scope="col" className="px-4 py-3 font-medium">Comunidad</th>
                  <th scope="col" className="px-4 py-3 font-medium">Microproyecto</th>
                  <th scope="col" className="px-4 py-3 font-medium">Rol</th>
                  <th scope="col" className="px-4 py-3 text-right font-medium">Al inicio</th>
                  <th scope="col" className="px-4 py-3 text-right font-medium">Acumulados</th>
                  <th scope="col" className="px-4 py-3 text-right font-medium">Pendientes</th>
                  <th scope="col" className="px-4 py-3"><span className="sr-only">Acciones</span></th>
                </tr>
              </thead>
              <tbody className={listado.isFetching ? "opacity-60" : undefined}>
                {datos!.elementos.map((p) => (
                  <tr key={p.id} className="border-t border-borde/60 hover:bg-crema/60">
                    <td className="px-4 py-3 font-medium text-bosque">
                      {p.nombre}
                      {!p.activo && <span className="ml-2 text-xs text-tenue">(inactivo)</span>}
                    </td>
                    <td className="px-4 py-3">{p.comunidad}</td>
                    <td className="px-4 py-3">{p.microproyecto ?? "—"}</td>
                    <td className="px-4 py-3">{p.rol ? NOMBRE_ROL[p.rol] : "—"}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{puntos(p.puntos_iniciales)}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{puntos(p.puntos_acumulados)}</td>
                    <td className="px-4 py-3 text-right"><Saldo valor={p.puntos_pendientes} /></td>
                    <td className="px-4 py-3 text-right">
                      <Link to={`/voluntariado/integrantes/${p.id}`} className="text-sm font-medium whitespace-nowrap text-olivo hover:underline">
                        Ver expediente<span className="sr-only"> de {p.nombre}</span>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {datos && totalPaginas > 1 && (
          <nav aria-label="Paginación" className="flex items-center justify-end gap-2 border-t border-borde/60 px-4 py-3 text-sm">
            <Boton variante="secundario" tamano="sm" disabled={pagina <= 1} onClick={() => cambiar({ pagina: pagina - 1 })}>
              <ChevronLeft className="size-4" aria-hidden /> Anterior
            </Boton>
            <span className="text-tenue">Página {pagina} de {totalPaginas}</span>
            <Boton variante="secundario" tamano="sm" disabled={pagina >= totalPaginas} onClick={() => cambiar({ pagina: pagina + 1 })}>
              Siguiente <ChevronRight className="size-4" aria-hidden />
            </Boton>
          </nav>
        )}
      </Tarjeta>
    </div>
  );
}

function Indicador({ titulo, valor }: { titulo: string; valor: number }) {
  return (
    <Tarjeta className="px-6 py-5">
      <p className="text-sm text-tenue">{titulo}</p>
      <p className="mt-1 font-titulo text-3xl font-semibold text-bosque tabular-nums">{valor}</p>
    </Tarjeta>
  );
}

function Filtro({
  etiqueta,
  valor,
  alCambiar,
  children,
}: {
  etiqueta: string;
  valor: string | number | undefined;
  alCambiar: (valor: string) => void;
  children: React.ReactNode;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs font-medium text-tenue">{etiqueta}</span>
      <Seleccion value={valor ?? ""} onChange={(e) => alCambiar(e.target.value)}>
        {children}
      </Seleccion>
    </label>
  );
}
