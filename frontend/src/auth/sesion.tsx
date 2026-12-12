import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { alExpirarSesion, api, tokenGuardado } from "@/api/cliente";
import type { Token, Yo } from "@/api/tipos";
import { borradores } from "./borradores";

interface ContextoSesion {
  /** Datos de /api/auth/me; null si no hay sesión. */
  yo: Yo | null;
  cargando: boolean;
  /** Motivo por el que se cerró la sesión, para avisarlo en el inicio de sesión. */
  motivoCierre: "vencida" | null;
  iniciarSesion: (email: string, password: string) => Promise<Yo>;
  cambiarPassword: (actual: string, nueva: string) => Promise<void>;
  cerrarSesion: () => void;
}

const Contexto = createContext<ContextoSesion | null>(null);

export function ProveedorSesion({ children }: { children: ReactNode }) {
  const cliente = useQueryClient();
  const [token, setToken] = useState(() => tokenGuardado.leer());
  const [motivoCierre, setMotivoCierre] = useState<"vencida" | null>(null);

  const consulta = useQuery({
    queryKey: ["sesion", token],
    queryFn: () => api<Yo>("/auth/me"),
    enabled: token !== null,
    staleTime: Infinity,
    retry: false,
  });

  /** Borra el token y toda la información en caché, para que otra sesión no la vea. */
  const limpiar = useCallback(
    (motivo: "vencida" | null) => {
      tokenGuardado.borrar();
      cliente.clear();
      setToken(null);
      setMotivoCierre(motivo);
      // Si fue un cierre voluntario, los borradores se descartan.
      if (motivo === null) borradores.descartarTodo();
    },
    [cliente],
  );

  useEffect(() => alExpirarSesion(() => limpiar("vencida")), [limpiar]);

  const iniciarSesion = useCallback(
    async (email: string, password: string) => {
      const respuesta = await api<Token>("/auth/login", {
        metodo: "POST",
        cuerpo: { email, password },
        sinSesion: true,
      });
      cliente.clear();
      tokenGuardado.guardar(respuesta.token);
      const yo = await api<Yo>("/auth/me");
      // Un borrador pendiente solo se conserva si vuelve a entrar la misma persona.
      borradores.conservarSoloDe(yo.usuario_id);
      cliente.setQueryData(["sesion", respuesta.token], yo);
      setMotivoCierre(null);
      setToken(respuesta.token);
      return yo;
    },
    [cliente],
  );

  const cambiarPassword = useCallback(
    async (actual: string, nueva: string) => {
      const respuesta = await api<Token>("/auth/cambiar-password", {
        metodo: "POST",
        cuerpo: { password_actual: actual, password_nueva: nueva },
      });
      tokenGuardado.guardar(respuesta.token);
      const yo = await api<Yo>("/auth/me");
      cliente.setQueryData(["sesion", respuesta.token], yo);
      setToken(respuesta.token);
    },
    [cliente],
  );

  const valor = useMemo<ContextoSesion>(
    () => ({
      yo: token ? (consulta.data ?? null) : null,
      cargando: token !== null && consulta.isPending,
      motivoCierre,
      iniciarSesion,
      cambiarPassword,
      cerrarSesion: () => limpiar(null),
    }),
    [token, consulta.data, consulta.isPending, motivoCierre, iniciarSesion, cambiarPassword, limpiar],
  );

  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>;
}

export function useSesion() {
  const valor = useContext(Contexto);
  if (!valor) throw new Error("useSesion debe usarse dentro de ProveedorSesion");
  return valor;
}

/** La sesión ya cargada. Solo para pantallas detrás de <RequiereSesion>. */
export function useYo(): Yo {
  const { yo } = useSesion();
  if (!yo) throw new Error("No hay sesión");
  return yo;
}
