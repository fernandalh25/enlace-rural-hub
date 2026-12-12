import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "react-router-dom";
import { ErrorApi } from "@/api/cliente";
import { ProveedorSesion } from "@/auth/sesion";
import { router } from "./rutas";

export function crearClienteConsultas() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        // 401, 403 y 404 no se arreglan reintentando.
        retry: (intentos, error) =>
          intentos < 2 && !(error instanceof ErrorApi && [401, 403, 404].includes(error.estado)),
        refetchOnWindowFocus: false,
      },
      // Las escrituras nunca se reintentan solas (ver el registro en lote).
      mutations: { retry: false },
    },
  });
}

const clienteConsultas = crearClienteConsultas();

export function App() {
  return (
    <QueryClientProvider client={clienteConsultas}>
      <ProveedorSesion>
        <RouterProvider router={router} />
      </ProveedorSesion>
    </QueryClientProvider>
  );
}
