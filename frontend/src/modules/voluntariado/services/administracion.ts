import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/cliente";
import type { CodigoRol, Cuenta, Expediente } from "@/api/tipos";

/** Mutaciones de administración de personas (solo Mesa). Al terminar refrescan las consultas. */
function useMutacion<V, R>(fn: (v: V) => Promise<R>) {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => cliente.invalidateQueries({ queryKey: ["integrantes"] }),
  });
}

export interface NuevoIntegrante {
  nombre: string;
  comunidad_id: number;
  microproyecto_id: number;
  fecha_ingreso: string;
}

export const useAlta = () =>
  useMutacion((d: NuevoIntegrante) => api<Expediente>("/integrantes", { metodo: "POST", cuerpo: d }));

export const useEdicionIntegrante = (id: number) =>
  useMutacion((d: { nombre?: string; activo?: boolean }) =>
    api<Expediente>(`/integrantes/${id}`, { metodo: "PATCH", cuerpo: d }),
  );

export const useCambioRol = (id: number) =>
  useMutacion((rol: CodigoRol) => api<Expediente>(`/integrantes/${id}/rol`, { metodo: "PUT", cuerpo: { rol } }));

export const useCambioMicroproyecto = (id: number) =>
  useMutacion((d: { microproyecto_id: number; desde: string }) =>
    api<Expediente>(`/integrantes/${id}/microproyecto`, { metodo: "PUT", cuerpo: d }),
  );

export const useNuevaCuenta = (id: number) =>
  useMutacion((email: string) => api<Cuenta>(`/integrantes/${id}/cuenta`, { metodo: "POST", cuerpo: { email } }));

export const useEdicionCuenta = (id: number) =>
  useMutacion((d: { activo?: boolean; restablecer_password?: boolean }) =>
    api<Cuenta>(`/integrantes/${id}/cuenta`, { metodo: "PATCH", cuerpo: d }),
  );
