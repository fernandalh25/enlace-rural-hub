import type { HTMLAttributes } from "react";
import { cn } from "@/utils/cn";

export function Tarjeta({ className, ...resto }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-tarjeta border border-borde/70 bg-superficie shadow-suave", className)} {...resto} />;
}
