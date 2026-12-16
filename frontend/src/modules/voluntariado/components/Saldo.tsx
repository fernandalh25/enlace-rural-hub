import { saldo } from "@/utils/formato";
import { cn } from "@/utils/cn";

/** Saldo con su lectura en texto (no solo color): pendiente, sin pendientes o a favor. */
export function Saldo({ valor, className }: { valor: number | null | undefined; className?: string }) {
  const { texto, estado } = saldo(valor);
  return (
    <span
      className={cn(
        "font-medium tabular-nums",
        estado === "favor" && "text-exito",
        estado === "cero" && "text-tenue",
        className,
      )}
    >
      {texto}
      {estado === "cero" && <span className="sr-only"> (sin puntos pendientes)</span>}
    </span>
  );
}
