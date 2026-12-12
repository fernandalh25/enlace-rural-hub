import { cva, type VariantProps } from "class-variance-authority";
import { Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/utils/cn";

const estilos = cva(
  "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-60 cursor-pointer",
  {
    variants: {
      variante: {
        primario: "bg-bosque text-crema hover:bg-bosque-oscuro",
        secundario: "border border-borde bg-superficie text-bosque hover:bg-destacado",
        suave: "bg-destacado text-bosque hover:bg-salvia",
        fantasma: "text-bosque hover:bg-destacado",
        peligro: "bg-error text-white hover:bg-error/90",
      },
      tamano: {
        sm: "h-8 px-3 text-sm",
        md: "h-10 px-4 text-sm",
        lg: "h-11 px-5 text-base",
      },
    },
    defaultVariants: { variante: "primario", tamano: "md" },
  },
);

interface Props extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof estilos> {
  cargando?: boolean;
}

export function Boton({ className, variante, tamano, cargando, disabled, children, type = "button", ...resto }: Props) {
  return (
    <button
      type={type}
      className={cn(estilos({ variante, tamano }), className)}
      disabled={disabled || cargando}
      aria-busy={cargando || undefined}
      {...resto}
    >
      {cargando && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}
