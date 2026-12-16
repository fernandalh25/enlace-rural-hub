import { Eye, EyeOff } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { ErrorApi } from "@/api/cliente";
import { useSesion } from "@/auth/sesion";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { Campo, Entrada } from "@/components/ui/campo";
import { PaisajeLogin } from "@/components/ilustraciones";
import { Marca } from "@/components/marca";
import { DisenoAcceso } from "./DisenoAcceso";

interface Datos {
  email: string;
  password: string;
}

export function Entrar() {
  const { yo, iniciarSesion, motivoCierre } = useSesion();
  const navegar = useNavigate();
  const ubicacion = useLocation();
  const [verPassword, setVerPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState } = useForm<Datos>();

  if (yo) return <Navigate to="/" replace />;

  const enviar = handleSubmit(async ({ email, password }) => {
    setError(null);
    try {
      const nuevo = await iniciarSesion(email.trim(), password);
      const desde = (ubicacion.state as { desde?: string } | null)?.desde;
      navegar(nuevo.debe_cambiar_password ? "/cambiar-contrasena" : (desde ?? "/"), { replace: true });
    } catch (e) {
      // La API no distingue si el correo existe; aquí tampoco.
      setError(e instanceof ErrorApi ? e.message : "No se pudo iniciar sesión.");
    }
  });

  return (
    <DisenoAcceso
      panel={
        <>
          <Marca />
          <PaisajeLogin className="mt-auto w-full" />
          <p className="font-titulo text-xl font-semibold">Juntes construimos comunidad.</p>
        </>
      }
    >
      <h1 className="text-2xl font-semibold">Te damos la bienvenida</h1>
      <p className="mt-1 text-sm text-tenue">Ingresa a tu cuenta de Enlace Rural.</p>
      <form onSubmit={enviar} className="mt-6 flex flex-col gap-4" noValidate>
        {motivoCierre === "vencida" && !error && (
          <Aviso tono="aviso" titulo="Tu sesión terminó">
            Por seguridad, las sesiones duran 4 horas. Vuelve a entrar para continuar.
          </Aviso>
        )}
        {error && <Aviso tono="error">{error}</Aviso>}
        <Campo id="email" etiqueta="Correo electrónico" error={formState.errors.email?.message}>
          <Entrada
            id="email"
            type="email"
            autoComplete="username"
            placeholder="Tu correo"
            aria-invalid={!!formState.errors.email}
            {...register("email", { required: "Escribe tu correo." })}
          />
        </Campo>
        <Campo id="password" etiqueta="Contraseña" error={formState.errors.password?.message}>
          <div className="relative">
            <Entrada
              id="password"
              type={verPassword ? "text" : "password"}
              autoComplete="current-password"
              className="pr-10"
              aria-invalid={!!formState.errors.password}
              {...register("password", { required: "Escribe tu contraseña." })}
            />
            <button
              type="button"
              onClick={() => setVerPassword((v) => !v)}
              className="absolute inset-y-0 right-0 grid w-10 cursor-pointer place-items-center text-tenue hover:text-bosque"
              aria-label={verPassword ? "Ocultar contraseña" : "Mostrar contraseña"}
              aria-pressed={verPassword}
            >
              {verPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
            </button>
          </div>
        </Campo>
        <Boton type="submit" tamano="lg" cargando={formState.isSubmitting} className="mt-2 w-full">
          Iniciar sesión
        </Boton>
        <p className="text-center text-xs text-tenue">Acceso exclusivo para integrantes.</p>
      </form>
    </DisenoAcceso>
  );
}
