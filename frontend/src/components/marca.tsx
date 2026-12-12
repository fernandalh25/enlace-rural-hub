import { Sprout } from "lucide-react";
import { cn } from "@/utils/cn";

/** Logotipo tipográfico provisional «enlace rural. / HUB». */
export function Marca({ className, claro = true }: { className?: string; claro?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", claro ? "text-crema" : "text-bosque", className)}>
      <Sprout className="size-6" aria-hidden />
      <span className="flex flex-col leading-none">
        <span className="font-titulo text-lg font-semibold tracking-tight">enlace rural.</span>
        <span className="mt-1 text-[0.65rem] tracking-[0.35em] opacity-80">HUB</span>
      </span>
    </span>
  );
}
