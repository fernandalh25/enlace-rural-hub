import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { api, ErrorApi } from "@/api/cliente";
import type { ErrorElemento, LoteRegistrado, Movimiento, NuevoLote } from "@/api/tipos";
import { nuevoUuid } from "@/utils/uuid";

/**
 * Envía un lote cuidando que no se duplique:
 * - el `lote_id` se crea una vez y se reutiliza si el envío falla y se reintenta;
 * - solo después de una respuesta exitosa se crea uno nuevo para la siguiente captura;
 * - nunca se reintenta solo.
 */
export function useEnvioLote() {
  const cliente = useQueryClient();
  const loteId = useRef(nuevoUuid());
  const [errores, setErrores] = useState<ErrorElemento[]>([]);

  const mutacion = useMutation({
    mutationFn: (lote: Omit<NuevoLote, "lote_id">) =>
      api<LoteRegistrado>("/movimientos", { metodo: "POST", cuerpo: { ...lote, lote_id: loteId.current } }),
    onMutate: () => setErrores([]),
    onSuccess: async () => {
      loteId.current = nuevoUuid();
      await cliente.invalidateQueries({ queryKey: ["integrantes"] });
    },
    onError: (error) => {
      if (error instanceof ErrorApi && Array.isArray(error.cuerpo.errores)) {
        setErrores(error.cuerpo.errores as ErrorElemento[]);
      }
    },
  });

  return {
    ...mutacion,
    errores,
    /** Empieza una captura nueva (descarta el id del lote anterior). */
    reiniciar: () => {
      loteId.current = nuevoUuid();
      setErrores([]);
      mutacion.reset();
    },
  };
}

export function useReverso() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: number; motivo: string }) =>
      api<Movimiento>(`/movimientos/${id}/reverso`, { metodo: "POST", cuerpo: { motivo } }),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ["integrantes"] }),
  });
}
