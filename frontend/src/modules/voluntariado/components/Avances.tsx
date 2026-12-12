import { CheckCircle2 } from "lucide-react";
import type { Progreso } from "@/api/tipos";
import { Insignia } from "@/components/ui/insignia";
import { Tarjeta } from "@/components/ui/tarjeta";
import { pct, puntos } from "@/utils/formato";

const limitar = (v: number) => Math.min(Math.max(v, 0), 100);

/** Avance histórico: camino a la liberación (16 puntos). */
export function AvanceHistorico({ progreso }: { progreso: Progreso }) {
  const radio = 42;
  const circunferencia = 2 * Math.PI * radio;
  const relleno = (limitar(progreso.liberacion_pct) / 100) * circunferencia;
  return (
    <Tarjeta className="flex items-center gap-6 p-6">
      <svg viewBox="0 0 100 100" className="size-28 shrink-0 -rotate-90" role="img" aria-label={`Avance histórico: ${pct(progreso.liberacion_pct)}`}>
        <circle cx="50" cy="50" r={radio} fill="none" stroke="var(--color-destacado)" strokeWidth="10" />
        <circle
          cx="50"
          cy="50"
          r={radio}
          fill="none"
          stroke="var(--color-bosque)"
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={`${relleno} ${circunferencia}`}
        />
        <text x="50" y="50" className="rotate-90 fill-bosque font-titulo text-[18px] font-semibold" style={{ transformOrigin: "50px 50px" }} textAnchor="middle" dominantBaseline="central">
          {pct(progreso.liberacion_pct)}
        </text>
      </svg>
      <div>
        <h3 className="text-lg font-semibold">Camino a la liberación</h3>
        <p className="mt-1 text-sm text-tenue">Avance histórico hacia la meta de {puntos(progreso.meta_liberacion)} puntos.</p>
      </div>
    </Tarjeta>
  );
}

/** Avance del semestre: puntos del semestre contra su meta (puede ser menor que la general). */
export function AvanceSemestre({ progreso }: { progreso: Progreso }) {
  const { meta_semestre: meta, puntos_semestre, semestre_pct, meta_semestre_cumplida } = progreso;
  return (
    <Tarjeta className="flex flex-col justify-center gap-3 p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-lg font-semibold">Meta del semestre</h3>
        {meta_semestre_cumplida && (
          <Insignia tono="exito">
            <CheckCircle2 className="size-3.5" aria-hidden /> Meta del semestre cumplida
          </Insignia>
        )}
      </div>
      {meta == null ? (
        <p className="text-sm text-tenue">Este periodo no tiene una meta definida.</p>
      ) : meta === 0 ? (
        <p className="text-sm text-tenue">Empezó el semestre sin puntos pendientes.</p>
      ) : (
        <>
          <div
            className="h-3 overflow-hidden rounded-full bg-destacado"
            role="progressbar"
            aria-label="Avance del semestre"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={limitar(semestre_pct ?? 0)}
            aria-valuetext={`${puntos(puntos_semestre)} de ${puntos(meta)} puntos`}
          >
            <div className="h-full rounded-full bg-olivo" style={{ width: `${limitar(semestre_pct ?? 0)}%` }} />
          </div>
          <p className="text-sm text-tenue">
            <span className="font-medium text-texto tabular-nums">{puntos(puntos_semestre)}</span> de{" "}
            <span className="tabular-nums">{puntos(meta)}</span> puntos · {pct(semestre_pct)}
          </p>
        </>
      )}
    </Tarjeta>
  );
}
