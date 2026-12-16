import { queryOptions } from "@tanstack/react-query";
import { api } from "@/api/cliente";
import type { Catalogos, Expediente, FiltrosListado, Historial, Listado } from "@/api/tipos";

export const catalogosQuery = () =>
  queryOptions({
    queryKey: ["catalogos"],
    queryFn: () => api<Catalogos>("/catalogos"),
    staleTime: 5 * 60_000,
  });

export const listadoQuery = (filtros: FiltrosListado) =>
  queryOptions({
    queryKey: ["integrantes", "lista", filtros],
    queryFn: () => api<Listado>("/integrantes", { parametros: { ...filtros } }),
  });

export const expedienteQuery = (id: number, periodo?: string) =>
  queryOptions({
    queryKey: ["integrantes", "expediente", id, periodo ?? null],
    queryFn: () => api<Expediente>(`/integrantes/${id}`, { parametros: { periodo } }),
  });

export const movimientosQuery = (id: number, pagina: number) =>
  queryOptions({
    queryKey: ["integrantes", "movimientos", id, pagina],
    queryFn: () =>
      api<Historial>(`/integrantes/${id}/movimientos`, { parametros: { pagina, por_pagina: 20 } }),
  });

/** Todas las personas activas del alcance (para elegir participantes), recorriendo páginas. */
export const participantesQuery = () =>
  queryOptions({
    queryKey: ["integrantes", "participantes"],
    queryFn: async () => {
      const todos: Listado["elementos"] = [];
      for (let pagina = 1; ; pagina++) {
        const r = await api<Listado>("/integrantes", { parametros: { activo: true, pagina, por_pagina: 200 } });
        todos.push(...r.elementos);
        if (todos.length >= r.resumen.personas || r.elementos.length === 0) break;
      }
      return todos.sort((a, b) => a.nombre.localeCompare(b.nombre, "es"));
    },
  });
