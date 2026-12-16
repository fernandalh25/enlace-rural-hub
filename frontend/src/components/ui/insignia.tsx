import { cva, type VariantProps } from "class-variance-authority";
import type { HTMLAttributes } from "react";
import { cn } from "@/utils/cn";

const estilos = cva("inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium", {
  variants: {
    tono: {
      exito: "bg-exito-fondo text-exito",
      error: "bg-error-fondo text-error",
      aviso: "bg-aviso-fondo text-aviso",
      neutro: "bg-neutro-fondo text-neutro",
      marca: "bg-destacado text-bosque",
    },
  },
  defaultVariants: { tono: "neutro" },
});

export function Insignia({ className, tono, ...resto }: HTMLAttributes<HTMLSpanElement> & VariantProps<typeof estilos>) {
  return <span className={cn(estilos({ tono }), className)} {...resto} />;
}
