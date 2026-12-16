import type { Expediente } from "@/api/tipos";
import { Vacio } from "@/components/ui/estados";

const fmt = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 2 });

/** Conteos por periodo. Celda vacía en el archivo → "—", distinta de 0. */
export function TablaActividades({ resumen }: { resumen: Expediente["resumen"] }) {
  if (resumen.filas.length === 0) return <Vacio titulo="Sin actividades registradas" />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Actividades por periodo</caption>
        <thead className="text-left text-xs tracking-wide text-tenue uppercase">
          <tr>
            <th scope="col" className="py-2 pr-4 font-medium">Actividad</th>
            {resumen.columnas.map((c) => (
              <th key={c} scope="col" className="px-4 py-2 text-right font-medium">{c}</th>
            ))}
            <th scope="col" className="py-2 pl-4 text-right font-medium">Total</th>
          </tr>
        </thead>
        <tbody>
          {resumen.filas.map((f) => (
            <tr key={f.tipo} className="border-t border-borde/60">
              <th scope="row" className="py-2.5 pr-4 text-left font-normal">
                {f.nombre}
                {f.tipo === "FASE_CONTACTO" && <span className="text-tenue"> (días)</span>}
              </th>
              {f.valores.map((v, i) => (
                <td key={i} className="px-4 py-2.5 text-right tabular-nums">
                  {v == null ? <span className="text-tenue" title="Sin dato en el archivo">—</span> : fmt.format(v)}
                </td>
              ))}
              <td className="py-2.5 pl-4 text-right font-medium tabular-nums">{fmt.format(f.total)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
