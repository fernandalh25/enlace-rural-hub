import { Outlet } from "react-router-dom";
import { Encabezado } from "./Encabezado";

export function Principal() {
  return (
    <div className="flex min-h-screen flex-col">
      <Encabezado />
      <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-8">
        <Outlet />
      </main>
      <footer className="py-6 text-center text-xs text-tenue">Enlace Rural Hub · Construyendo comunidad</footer>
    </div>
  );
}
