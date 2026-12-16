import type { ReactNode } from "react";

/** Composición de dos columnas del inicio de sesión: panel verde + formulario claro. */
export function DisenoAcceso({ panel, children }: { panel: ReactNode; children: ReactNode }) {
  return (
    <main className="grid min-h-screen place-items-center p-6">
      <div className="grid w-full max-w-4xl overflow-hidden rounded-2xl bg-superficie shadow-suave md:grid-cols-2">
        <div className="hidden min-h-[28rem] flex-col gap-6 bg-bosque p-8 text-crema md:flex">{panel}</div>
        <div className="flex flex-col justify-center p-8 md:p-10">{children}</div>
      </div>
    </main>
  );
}
