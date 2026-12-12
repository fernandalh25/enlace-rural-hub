import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/utils/cn";

const TONOS = {
  exito: { clase: "border-exito/30 bg-exito-fondo text-exito", Icono: CheckCircle2 },
  error: { clase: "border-error/30 bg-error-fondo text-error", Icono: XCircle },
  aviso: { clase: "border-aviso/30 bg-aviso-fondo text-aviso", Icono: AlertTriangle },
  info: { clase: "border-olivo/30 bg-destacado text-bosque", Icono: Info },
};

export function Aviso({
  tono = "info",
  titulo,
  children,
  className,
}: {
  tono?: keyof typeof TONOS;
  titulo?: ReactNode;
  children?: ReactNode;
  className?: string;
}) {
  const { clase, Icono } = TONOS[tono];
  return (
    <div
      role={tono === "error" ? "alert" : "status"}
      className={cn("flex gap-3 rounded-lg border px-4 py-3 text-sm", clase, className)}
    >
      <Icono className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="space-y-1">
        {titulo && <p className="font-semibold">{titulo}</p>}
        {children && <div className="text-texto">{children}</div>}
      </div>
    </div>
  );
}
