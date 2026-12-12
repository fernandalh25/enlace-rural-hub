import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Undo2 } from "lucide-react";
import { useState } from "react";
import type { Movimiento } from "@/api/tipos";
import { Boton } from "@/components/ui/boton";
import { Cargando, ErrorCarga, Vacio } from "@/components/ui/estados";
import { Insignia } from "@/components/ui/insignia";
import { fecha, puntos } from "@/utils/formato";
import { movimientosQuery } from "../services/consultas";

const fmt = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 2 });
const CLASE = { REGISTRO: "Registro", AJUSTE: "Ajuste", REVERSO: "Reverso" } as const;

export function TablaMovimientos({
  integranteId,
  puedeEditar,
  alRevertir,
}: {
  integranteId: number;
  puedeEditar: boolean;
  alRevertir: (m: Movimiento) => void;
}) {
  const [pagina, setPagina] = useState(1);
  const consulta = useQuery({ ...movimientosQuery(integranteId, pagina), placeholderData: keepPreviousData });
  if (consulta.isPending) return <Cargando />;
  if (consulta.isError) return <ErrorCarga error={consulta.error} reintentar={() => consulta.refetch()} />;
  const { elementos, total, por_pagina } = consulta.data;
  if (elementos.length === 0)
    return <Vacio titulo="Sin movimientos">Aquí aparecerán las actividades registradas después de la carga del semestre.</Vacio>;
  const conCreador = elementos.some((m) => m.creado_por_nombre != null);
  const paginas = Math.max(1, Math.ceil(total / por_pagina));

  return (
    <div>
      <p className="mb-3 text-xs text-tenue">Los movimientos no se borran: los errores se corrigen con un ajuste o un reverso.</p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Historial de movimientos</caption>
          <thead className="text-left text-xs tracking-wide text-tenue uppercase">
            <tr>
              <th scope="col" className="py-2 pr-3 font-medium">Fecha</th>
              <th scope="col" className="px-3 py-2 font-medium">Actividad</th>
              <th scope="col" className="px-3 py-2 font-medium">Clase</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Cantidad</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Peso</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Puntos</th>
              <th scope="col" className="px-3 py-2 font-medium">Motivo / estado</th>
              {conCreador && <th scope="col" className="px-3 py-2 font-medium">Registró</th>}
              {puedeEditar && <th scope="col" className="py-2 pl-3"><span className="sr-only">Acciones</span></th>}
            </tr>
          </thead>
          <tbody className={consulta.isFetching ? "opacity-60" : undefined}>
            {elementos.map((m) => (
              <tr key={m.id} className="border-t border-borde/60 align-top">
                <td className="py-2.5 pr-3 whitespace-nowrap tabular-nums">{fecha(m.fecha_actividad ?? m.creado_en)}</td>
                <td className="px-3 py-2.5">
                  <span className={m.revertido ? "line-through decoration-tenue" : undefined}>{m.tipo_nombre}</span>
                  {m.lote_descripcion && <span className="block text-xs text-tenue">{m.lote_descripcion}</span>}
                </td>
                <td className="px-3 py-2.5">{CLASE[m.clase]}</td>
                <td className="px-3 py-2.5 text-right tabular-nums">{fmt.format(m.cantidad)}</td>
                <td className="px-3 py-2.5 text-right tabular-nums">{fmt.format(m.peso_aplicado)}</td>
                <td className="px-3 py-2.5 text-right font-medium tabular-nums">{m.puntos > 0 ? "+" : ""}{puntos(m.puntos)}</td>
                <td className="px-3 py-2.5">
                  {m.revertido && <Insignia tono="aviso">Revertido</Insignia>}
                  {m.clase === "REVERSO" && m.revierte_id && <Insignia tono="neutro">Revierte el movimiento #{m.revierte_id}</Insignia>}
                  {m.motivo && <span className="mt-1 block text-xs text-tenue">{m.motivo}</span>}
                </td>
                {conCreador && <td className="px-3 py-2.5 text-xs text-tenue">{m.creado_por_nombre ?? "—"}</td>}
                {puedeEditar && (
                  <td className="py-2.5 pl-3 text-right">
                    {m.clase !== "REVERSO" && !m.revertido && (
                      <Boton variante="fantasma" tamano="sm" onClick={() => alRevertir(m)}>
                        <Undo2 className="size-4" aria-hidden /> Revertir
                        <span className="sr-only"> movimiento #{m.id}</span>
                      </Boton>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {paginas > 1 && (
        <nav aria-label="Paginación de movimientos" className="mt-3 flex items-center justify-end gap-2 text-sm">
          <Boton variante="secundario" tamano="sm" disabled={pagina <= 1} onClick={() => setPagina(pagina - 1)}>
            <ChevronLeft className="size-4" aria-hidden /> Anterior
          </Boton>
          <span className="text-tenue">Página {pagina} de {paginas}</span>
          <Boton variante="secundario" tamano="sm" disabled={pagina >= paginas} onClick={() => setPagina(pagina + 1)}>
            Siguiente <ChevronRight className="size-4" aria-hidden />
          </Boton>
        </nav>
      )}
    </div>
  );
}
