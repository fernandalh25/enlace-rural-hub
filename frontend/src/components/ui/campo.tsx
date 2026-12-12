import { forwardRef, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { cn } from "@/utils/cn";

const base =
  "w-full rounded-lg border border-borde bg-superficie px-3 text-sm text-texto placeholder:text-tenue/70 focus:border-olivo focus:outline-none focus:ring-2 focus:ring-olivo/30 disabled:bg-neutro-fondo aria-[invalid=true]:border-error";

export const Entrada = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...resto }, ref) => <input ref={ref} className={cn(base, "h-10", className)} {...resto} />,
);
Entrada.displayName = "Entrada";

export const Seleccion = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className, ...resto }, ref) => <select ref={ref} className={cn(base, "h-10 pr-8", className)} {...resto} />,
);
Seleccion.displayName = "Seleccion";

export const AreaTexto = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className, ...resto }, ref) => <textarea ref={ref} className={cn(base, "min-h-20 py-2", className)} {...resto} />,
);
AreaTexto.displayName = "AreaTexto";

/** Etiqueta + control + ayuda o error, enlazados para lectores de pantalla. */
export function Campo({
  id,
  etiqueta,
  error,
  ayuda,
  children,
  className,
}: {
  id: string;
  etiqueta: ReactNode;
  error?: string;
  ayuda?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <label htmlFor={id} className="text-sm font-medium text-texto">
        {etiqueta}
      </label>
      {children}
      {error ? (
        <p id={`${id}-error`} className="text-sm text-error" role="alert">
          {error}
        </p>
      ) : ayuda ? (
        <p id={`${id}-ayuda`} className="text-xs text-tenue">
          {ayuda}
        </p>
      ) : null}
    </div>
  );
}
