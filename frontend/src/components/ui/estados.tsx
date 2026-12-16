import { Loader2, SearchX } from "lucide-react";
import type { ReactNode } from "react";
import { ErrorApi } from "@/api/cliente";
import { Aviso } from "./aviso";
import { Boton } from "./boton";

export function Cargando({ texto = "Cargando…" }: { texto?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-12 text-sm text-tenue" role="status">
      <Loader2 className="size-5 animate-spin text-olivo" aria-hidden />
      {texto}
    </div>
  );
}

export function Vacio({ titulo, children }: { titulo: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 py-12 text-center">
      <SearchX className="size-8 text-salvia" aria-hidden />
      <p className="font-medium text-bosque">{titulo}</p>
      {children && <p className="max-w-sm text-sm text-tenue">{children}</p>}
    </div>
  );
}

export function ErrorCarga({ error, reintentar }: { error: unknown; reintentar?: () => void }) {
  const mensaje = error instanceof ErrorApi ? error.message : "No se pudo cargar la información.";
  return (
    <Aviso tono="error" titulo="No se pudo cargar">
      <p>{mensaje}</p>
      {reintentar && (
        <Boton variante="secundario" tamano="sm" className="mt-2" onClick={reintentar}>
          Reintentar
        </Boton>
      )}
    </Aviso>
  );
}
