import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { ErrorApi } from "@/api/cliente";
import { useSesion, useYo } from "@/auth/sesion";
import { PaisajeLogin } from "@/components/ilustraciones";
import { Marca } from "@/components/marca";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { Campo, Entrada } from "@/components/ui/campo";
import { DisenoAcceso } from "./DisenoAcceso";

interface Datos {
  actual: string;
  nueva: string;
  confirmacion: string;
}

export function CambiarContrasena() {
  const yo = useYo();
  const { cambiarPassword, cerrarSesion } = useSesion();
  const navegar = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const [listo, setListo] = useState(false);
  const { register, handleSubmit, formState, getValues, reset } = useForm<Datos>();
  const obligatorio = yo.debe_cambiar_password;

  const enviar = handleSubmit(async ({ actual, nueva }) => {
    setError(null);
    try {
      await cambiarPassword(actual, nueva);
      reset();
      if (obligatorio) navegar("/", { replace: true });
      else setListo(true);
    } catch (e) {
      setError(e instanceof ErrorApi ? e.message : "No se pudo cambiar la contraseña.");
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
      <h1 className="text-2xl font-semibold">Cambiar contraseña</h1>
      <p className="mt-1 text-sm text-tenue">
        {obligatorio
          ? "Es tu primer ingreso. Elige una contraseña nueva para continuar."
          : "Escribe tu contraseña actual y la nueva."}
      </p>
      <form onSubmit={enviar} className="mt-6 flex flex-col gap-4" noValidate>
        {error && <Aviso tono="error">{error}</Aviso>}
        {listo && <Aviso tono="exito">Tu contraseña se cambió.</Aviso>}
        <Campo id="actual" etiqueta={obligatorio ? "Contraseña temporal" : "Contraseña actual"} error={formState.errors.actual?.message}>
          <Entrada
            id="actual"
            type="password"
            autoComplete="current-password"
            aria-invalid={!!formState.errors.actual}
            {...register("actual", { required: "Escribe tu contraseña actual." })}
          />
        </Campo>
        <Campo id="nueva" etiqueta="Contraseña nueva" error={formState.errors.nueva?.message} ayuda="Al menos 10 caracteres.">
          <Entrada
            id="nueva"
            type="password"
            autoComplete="new-password"
            aria-invalid={!!formState.errors.nueva}
            {...register("nueva", {
              required: "Escribe la contraseña nueva.",
              minLength: { value: 10, message: "Debe tener al menos 10 caracteres." },
            })}
          />
        </Campo>
        <Campo id="confirmacion" etiqueta="Confirma la contraseña nueva" error={formState.errors.confirmacion?.message}>
          <Entrada
            id="confirmacion"
            type="password"
            autoComplete="new-password"
            aria-invalid={!!formState.errors.confirmacion}
            {...register("confirmacion", {
              required: "Confirma la contraseña nueva.",
              validate: (v) => v === getValues("nueva") || "Las contraseñas no coinciden.",
            })}
          />
        </Campo>
        <Boton type="submit" tamano="lg" cargando={formState.isSubmitting} className="mt-2 w-full">
          Guardar contraseña
        </Boton>
        {obligatorio ? (
          <Boton variante="fantasma" onClick={() => { cerrarSesion(); navegar("/entrar", { replace: true }); }}>
            Cerrar sesión
          </Boton>
        ) : (
          <Link to="/" className="text-center text-sm text-olivo hover:underline">
            Volver al inicio
          </Link>
        )}
      </form>
    </DisenoAcceso>
  );
}
