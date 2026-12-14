import { useQuery } from "@tanstack/react-query";
import { Check, Copy, KeyRound, Pencil, Power, UserCog, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { ErrorApi } from "@/api/cliente";
import { NOMBRE_ROL, type CodigoRol, type Expediente } from "@/api/tipos";
import { useYo } from "@/auth/sesion";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { Campo, Entrada, Seleccion } from "@/components/ui/campo";
import { Dialogo } from "@/components/ui/dialogo";
import { fecha, hoyISO } from "@/utils/formato";
import { catalogosQuery } from "../services/consultas";
import {
  useAlta,
  useCambioMicroproyecto,
  useCambioRol,
  useEdicionCuenta,
  useEdicionIntegrante,
  useNuevaCuenta,
} from "../services/administracion";

const mensaje = (e: unknown) => (e instanceof ErrorApi ? e.message : "No se pudo guardar.");
const CORREO = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

type Accion = "nombre" | "persona" | "rol" | "microproyecto" | "cuenta" | "estadoCuenta" | "restablecer";

/** Pestaña «Administración» del expediente (solo Mesa). */
export function PanelAdministracion({ e }: { e: Expediente }) {
  const yo = useYo();
  const datos = e.administracion!;
  const cuenta = datos.cuenta;
  const [accion, setAccion] = useState<Accion | null>(null);
  const [temporal, setTemporal] = useState<{ email: string; password: string } | null>(null);
  const cerrar = () => setAccion(null);
  const propia = cuenta?.email === yo.email;

  return (
    <div className="space-y-6">
      <div className="grid gap-6 md:grid-cols-3">
        <section>
          <h3 className="mb-2 font-semibold">Cuenta</h3>
          {cuenta ? (
            <dl className="space-y-1 text-sm">
              <dt className="text-tenue">Correo</dt><dd className="break-all">{cuenta.email}</dd>
              <dt className="text-tenue">Estado</dt>
              <dd>{cuenta.activo ? "Activa" : "Desactivada"}{cuenta.debe_cambiar_password && " · contraseña temporal"}</dd>
            </dl>
          ) : (
            <p className="text-sm text-tenue">Sin cuenta.</p>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {cuenta ? (
              <>
                <Boton tamano="sm" variante="secundario" onClick={() => setAccion("restablecer")}>
                  <KeyRound className="size-4" aria-hidden /> Restablecer contraseña
                </Boton>
                {!propia && (
                  <Boton tamano="sm" variante="secundario" onClick={() => setAccion("estadoCuenta")}>
                    <Power className="size-4" aria-hidden /> {cuenta.activo ? "Desactivar cuenta" : "Activar cuenta"}
                  </Boton>
                )}
              </>
            ) : (
              <Boton tamano="sm" onClick={() => setAccion("cuenta")}>
                <UserPlus className="size-4" aria-hidden /> Crear cuenta
              </Boton>
            )}
          </div>
        </section>
        <section>
          <Historial titulo="Roles" filas={datos.historial_roles.map((r) => ({ texto: NOMBRE_ROL[r.codigo], desde: r.desde, hasta: r.hasta }))} />
          <Boton tamano="sm" variante="secundario" className="mt-3" onClick={() => setAccion("rol")}>
            <UserCog className="size-4" aria-hidden /> Cambiar rol
          </Boton>
        </section>
        <section>
          <Historial titulo="Microproyectos" filas={datos.historial_microproyectos.map((m) => ({ texto: m.codigo, desde: m.desde, hasta: m.hasta }))} />
          <Boton tamano="sm" variante="secundario" className="mt-3" onClick={() => setAccion("microproyecto")}>
            <Pencil className="size-4" aria-hidden /> Cambiar microproyecto
          </Boton>
        </section>
      </div>

      <section className="border-t border-borde pt-4">
        <h3 className="mb-2 font-semibold">Persona</h3>
        <div className="flex flex-wrap gap-2">
          <Boton tamano="sm" variante="secundario" onClick={() => setAccion("nombre")}>
            <Pencil className="size-4" aria-hidden /> Editar nombre
          </Boton>
          <Boton tamano="sm" variante="secundario" onClick={() => setAccion("persona")}>
            <Power className="size-4" aria-hidden /> {e.activo ? "Desactivar persona" : "Reactivar persona"}
          </Boton>
        </div>
      </section>

      <DialogoNombre abierto={accion === "nombre"} cerrar={cerrar} e={e} />
      <DialogoEstadoPersona abierto={accion === "persona"} cerrar={cerrar} e={e} />
      <DialogoRol abierto={accion === "rol"} cerrar={cerrar} e={e} />
      <DialogoMicroproyecto abierto={accion === "microproyecto"} cerrar={cerrar} e={e} />
      <DialogoCrearCuenta abierto={accion === "cuenta"} cerrar={cerrar} e={e} alCrear={setTemporal} />
      {cuenta && (
        <>
          <DialogoEstadoCuenta abierto={accion === "estadoCuenta"} cerrar={cerrar} e={e} activa={cuenta.activo} />
          <DialogoRestablecer abierto={accion === "restablecer"} cerrar={cerrar} e={e} email={cuenta.email} alRestablecer={setTemporal} />
        </>
      )}
      <DialogoContrasena datos={temporal} cerrar={() => setTemporal(null)} />
    </div>
  );
}

function Historial({ titulo, filas }: { titulo: string; filas: { texto: string; desde: string; hasta: string | null }[] }) {
  return (
    <div>
      <h3 className="mb-2 font-semibold">{titulo}</h3>
      <ul className="space-y-1 text-sm">
        {filas.map((f, i) => (
          <li key={i}>
            <span className="font-medium">{f.texto}</span>{" "}
            <span className="text-tenue">desde {fecha(f.desde)}{f.hasta ? ` hasta ${fecha(f.hasta)}` : " (actual)"}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

interface PropsDialogo {
  abierto: boolean;
  cerrar: () => void;
  e: Expediente;
}

function Pie({ cerrar, cargando, texto, variante }: { cerrar: () => void; cargando: boolean; texto: string; variante?: "peligro" }) {
  return (
    <div className="mt-6 flex justify-end gap-2">
      <Boton variante="secundario" onClick={cerrar} disabled={cargando}>Cancelar</Boton>
      <Boton type="submit" cargando={cargando} variante={variante ?? "primario"}>{texto}</Boton>
    </div>
  );
}

/** Reinicia el formulario y el error cada vez que se abre el diálogo. */
function useAlAbrir(abierto: boolean, reiniciar: () => void) {
  useEffect(() => {
    if (abierto) reiniciar();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [abierto]);
}

/* ------------------------------------------------------------ Persona */

function DialogoNombre({ abierto, cerrar, e }: PropsDialogo) {
  const edicion = useEdicionIntegrante(e.id);
  const { register, handleSubmit, formState, reset } = useForm({ defaultValues: { nombre: e.nombre } });
  useAlAbrir(abierto, () => { reset({ nombre: e.nombre }); edicion.reset(); });
  const enviar = handleSubmit((d) => edicion.mutateAsync({ nombre: d.nombre.trim() }).then(cerrar).catch(() => {}));
  return (
    <Dialogo abierto={abierto} alCambiar={(a) => !a && cerrar()} titulo="Editar nombre">
      <form onSubmit={enviar} className="flex flex-col gap-4" noValidate>
        {edicion.isError && <Aviso tono="error">{mensaje(edicion.error)}</Aviso>}
        <Campo id="ad-nombre" etiqueta="Nombre completo" error={formState.errors.nombre?.message}>
          <Entrada id="ad-nombre" maxLength={200} aria-invalid={!!formState.errors.nombre}
            {...register("nombre", { validate: (v) => v.trim() !== "" || "Escribe el nombre." })} />
        </Campo>
        <Pie cerrar={cerrar} cargando={edicion.isPending} texto="Guardar" />
      </form>
    </Dialogo>
  );
}

function DialogoEstadoPersona({ abierto, cerrar, e }: PropsDialogo) {
  const edicion = useEdicionIntegrante(e.id);
  useAlAbrir(abierto, () => edicion.reset());
  const desactivar = e.activo;
  const enviar = (ev: React.FormEvent) => {
    ev.preventDefault();
    edicion.mutateAsync({ activo: !desactivar }).then(cerrar).catch(() => {});
  };
  return (
    <Dialogo abierto={abierto} alCambiar={(a) => !a && cerrar()} titulo={desactivar ? "Desactivar persona" : "Reactivar persona"}
      descripcion={desactivar
        ? `${e.nombre} dejará de aparecer en la lista y no podrá iniciar sesión. Sus puntos e historial se conservan.`
        : `${e.nombre} volverá a aparecer en la lista y, si tiene cuenta activa, podrá iniciar sesión.`}>
      <form onSubmit={enviar} noValidate>
        {edicion.isError && <Aviso tono="error">{mensaje(edicion.error)}</Aviso>}
        <Pie cerrar={cerrar} cargando={edicion.isPending} texto={desactivar ? "Desactivar" : "Reactivar"} variante={desactivar ? "peligro" : undefined} />
      </form>
    </Dialogo>
  );
}

function DialogoRol({ abierto, cerrar, e }: PropsDialogo) {
  const { data: catalogos } = useQuery(catalogosQuery());
  const cambio = useCambioRol(e.id);
  const { register, handleSubmit, reset, watch } = useForm<{ rol: CodigoRol }>({ defaultValues: { rol: e.rol?.codigo } });
  useAlAbrir(abierto, () => { reset({ rol: e.rol?.codigo }); cambio.reset(); });
  const igual = watch("rol") === e.rol?.codigo;
  const enviar = handleSubmit((d) => cambio.mutateAsync(d.rol).then(cerrar).catch(() => {}));
  return (
    <Dialogo abierto={abierto} alCambiar={(a) => !a && cerrar()} titulo="Cambiar rol" descripcion={e.nombre}>
      <form onSubmit={enviar} className="flex flex-col gap-4" noValidate>
        {cambio.isError && <Aviso tono="error">{mensaje(cambio.error)}</Aviso>}
        <Campo id="ad-rol" etiqueta="Nuevo rol">
          <Seleccion id="ad-rol" {...register("rol")}>
            {(catalogos?.roles ?? []).map((r) => <option key={r.codigo} value={r.codigo}>{r.nombre}</option>)}
          </Seleccion>
        </Campo>
        <Aviso tono="aviso">El cambio se aplica la próxima vez que esta persona inicie sesión. El rol anterior queda en el historial.</Aviso>
        <div className="mt-2 flex justify-end gap-2">
          <Boton variante="secundario" onClick={cerrar} disabled={cambio.isPending}>Cancelar</Boton>
          <Boton type="submit" cargando={cambio.isPending} disabled={igual}>Cambiar rol</Boton>
        </div>
      </form>
    </Dialogo>
  );
}

function DialogoMicroproyecto({ abierto, cerrar, e }: PropsDialogo) {
  const { data: catalogos } = useQuery(catalogosQuery());
  const cambio = useCambioMicroproyecto(e.id);
  const inicial = { microproyecto_id: String(e.microproyecto?.id ?? ""), desde: hoyISO() };
  const { register, handleSubmit, reset, formState } = useForm({ defaultValues: inicial });
  useAlAbrir(abierto, () => { reset(inicial); cambio.reset(); });
  const enviar = handleSubmit((d) =>
    cambio.mutateAsync({ microproyecto_id: Number(d.microproyecto_id), desde: d.desde }).then(cerrar).catch(() => {}),
  );
  return (
    <Dialogo abierto={abierto} alCambiar={(a) => !a && cerrar()} titulo="Cambiar microproyecto" descripcion={e.nombre}>
      <form onSubmit={enviar} className="flex flex-col gap-4" noValidate>
        {cambio.isError && <Aviso tono="error">{mensaje(cambio.error)}</Aviso>}
        <Campo id="ad-mp" etiqueta="Nuevo microproyecto" error={formState.errors.microproyecto_id?.message}>
          <Seleccion id="ad-mp" {...register("microproyecto_id", { required: "Elige un microproyecto." })}>
            <option value="">Elige…</option>
            {(catalogos?.microproyectos ?? []).map((m) => <option key={m.id} value={m.id}>{m.codigo}</option>)}
          </Seleccion>
        </Campo>
        <Campo id="ad-desde" etiqueta="Desde" error={formState.errors.desde?.message}
          ayuda={e.microproyecto ? `El actual (${e.microproyecto.codigo}) es desde el ${fecha(e.microproyecto.desde)}.` : undefined}>
          <Entrada id="ad-desde" type="date" aria-invalid={!!formState.errors.desde}
            {...register("desde", { required: "Indica la fecha." })} />
        </Campo>
        <Pie cerrar={cerrar} cargando={cambio.isPending} texto="Cambiar microproyecto" />
      </form>
    </Dialogo>
  );
}

/* ------------------------------------------------------------ Cuenta */

type AlMostrar = (d: { email: string; password: string }) => void;

function DialogoCrearCuenta({ abierto, cerrar, e, alCrear }: PropsDialogo & { alCrear: AlMostrar }) {
  const nueva = useNuevaCuenta(e.id);
  const { register, handleSubmit, reset, formState } = useForm({ defaultValues: { email: "" } });
  useAlAbrir(abierto, () => { reset(); nueva.reset(); });
  const enviar = handleSubmit((d) =>
    nueva.mutateAsync(d.email.trim()).then((c) => {
      cerrar();
      if (c.password_temporal) alCrear({ email: c.email, password: c.password_temporal });
    }).catch(() => {}),
  );
  return (
    <Dialogo abierto={abierto} alCambiar={(a) => !a && cerrar()} titulo="Crear cuenta"
      descripcion={`Para que ${e.nombre} pueda iniciar sesión. Se genera una contraseña temporal que deberá cambiar al entrar.`}>
      <form onSubmit={enviar} className="flex flex-col gap-4" noValidate>
        {nueva.isError && <Aviso tono="error">{mensaje(nueva.error)}</Aviso>}
        <Campo id="ad-email" etiqueta="Correo" error={formState.errors.email?.message}>
          <Entrada id="ad-email" type="email" autoComplete="off" maxLength={254} aria-invalid={!!formState.errors.email}
            {...register("email", { validate: (v) => CORREO.test(v.trim()) || "Escribe un correo válido." })} />
        </Campo>
        <Pie cerrar={cerrar} cargando={nueva.isPending} texto="Crear cuenta" />
      </form>
    </Dialogo>
  );
}

function DialogoEstadoCuenta({ abierto, cerrar, e, activa }: PropsDialogo & { activa: boolean }) {
  const edicion = useEdicionCuenta(e.id);
  useAlAbrir(abierto, () => edicion.reset());
  const enviar = (ev: React.FormEvent) => {
    ev.preventDefault();
    edicion.mutateAsync({ activo: !activa }).then(cerrar).catch(() => {});
  };
  return (
    <Dialogo abierto={abierto} alCambiar={(a) => !a && cerrar()} titulo={activa ? "Desactivar cuenta" : "Activar cuenta"}
      descripcion={activa
        ? `${e.nombre} no podrá iniciar sesión hasta que se active de nuevo. Sus puntos no cambian.`
        : `${e.nombre} podrá volver a iniciar sesión con su contraseña.`}>
      <form onSubmit={enviar} noValidate>
        {edicion.isError && <Aviso tono="error">{mensaje(edicion.error)}</Aviso>}
        <Pie cerrar={cerrar} cargando={edicion.isPending} texto={activa ? "Desactivar" : "Activar"} variante={activa ? "peligro" : undefined} />
      </form>
    </Dialogo>
  );
}

function DialogoRestablecer({ abierto, cerrar, e, email, alRestablecer }: PropsDialogo & { email: string; alRestablecer: AlMostrar }) {
  const edicion = useEdicionCuenta(e.id);
  useAlAbrir(abierto, () => edicion.reset());
  const enviar = (ev: React.FormEvent) => {
    ev.preventDefault();
    edicion.mutateAsync({ restablecer_password: true }).then((c) => {
      cerrar();
      if (c.password_temporal) alRestablecer({ email, password: c.password_temporal });
    }).catch(() => {});
  };
  return (
    <Dialogo abierto={abierto} alCambiar={(a) => !a && cerrar()} titulo="Restablecer contraseña"
      descripcion={`Se genera una contraseña temporal para ${email}. La actual deja de funcionar.`}>
      <form onSubmit={enviar} noValidate>
        {edicion.isError && <Aviso tono="error">{mensaje(edicion.error)}</Aviso>}
        <Pie cerrar={cerrar} cargando={edicion.isPending} texto="Restablecer" />
      </form>
    </Dialogo>
  );
}

/** Muestra la contraseña temporal una sola vez. */
function DialogoContrasena({ datos, cerrar }: { datos: { email: string; password: string } | null; cerrar: () => void }) {
  const [copiado, setCopiado] = useState(false);
  const [entendido, setEntendido] = useState(false);
  useEffect(() => { setCopiado(false); setEntendido(false); }, [datos]);
  if (!datos) return null;
  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(datos.password);
      setCopiado(true);
    } catch {
      setCopiado(false);
    }
  };
  return (
    <Dialogo abierto alCambiar={(a) => !a && entendido && cerrar()} titulo="Contraseña temporal"
      descripcion={`Para ${datos.email}.`}>
      <div className="flex flex-col gap-4">
        <Aviso tono="aviso" titulo="Solo se muestra esta vez">
          Cópiala y entrégala por un medio privado. Al cerrar esta ventana no se podrá volver a ver;
          si se pierde, habrá que restablecerla. Al entrar, la persona deberá elegir una nueva.
        </Aviso>
        <div className="flex items-center gap-2">
          <code className="flex-1 rounded-lg bg-crema px-3 py-2 font-mono text-base break-all select-all" data-testid="password-temporal">
            {datos.password}
          </code>
          <Boton variante="secundario" onClick={copiar} aria-label="Copiar contraseña">
            {copiado ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
            {copiado ? "Copiada" : "Copiar"}
          </Boton>
        </div>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5" checked={entendido} onChange={(ev) => setEntendido(ev.target.checked)} />
          Ya la copié o la anoté.
        </label>
        <div className="flex justify-end">
          <Boton onClick={cerrar} disabled={!entendido}>Listo</Boton>
        </div>
      </div>
    </Dialogo>
  );
}

/* ------------------------------------------------------------ Alta */

export function DialogoAlta({ abierto, alCambiar }: { abierto: boolean; alCambiar: (a: boolean) => void }) {
  const { data: catalogos } = useQuery(catalogosQuery());
  const alta = useAlta();
  const navegar = useNavigate();
  const inicial = { nombre: "", comunidad_id: "", microproyecto_id: "", fecha_ingreso: hoyISO() };
  const { register, handleSubmit, reset, formState } = useForm({ defaultValues: inicial });
  useAlAbrir(abierto, () => { reset(inicial); alta.reset(); });
  const enviar = handleSubmit((d) =>
    alta.mutateAsync({
      nombre: d.nombre.trim(),
      comunidad_id: Number(d.comunidad_id),
      microproyecto_id: Number(d.microproyecto_id),
      fecha_ingreso: d.fecha_ingreso,
    }).then((nuevo) => {
      alCambiar(false);
      navegar(`/voluntariado/integrantes/${nuevo.id}`);
    }).catch(() => {}),
  );
  const err = formState.errors;
  return (
    <Dialogo abierto={abierto} alCambiar={alCambiar} titulo="Dar de alta"
      descripcion={`Nuevo ingreso al periodo ${catalogos?.periodo_abierto ?? ""}. Entra con rol Voluntariado y 16 puntos pendientes. La comunidad no se puede cambiar después.`}>
      <form onSubmit={enviar} className="flex flex-col gap-4" noValidate>
        {alta.isError && <Aviso tono="error">{mensaje(alta.error)}</Aviso>}
        <Campo id="al-nombre" etiqueta="Nombre completo" error={err.nombre?.message}>
          <Entrada id="al-nombre" maxLength={200} aria-invalid={!!err.nombre}
            {...register("nombre", { validate: (v) => v.trim() !== "" || "Escribe el nombre." })} />
        </Campo>
        <Campo id="al-comunidad" etiqueta="Comunidad" error={err.comunidad_id?.message}>
          <Seleccion id="al-comunidad" aria-invalid={!!err.comunidad_id} {...register("comunidad_id", { required: "Elige la comunidad." })}>
            <option value="">Elige…</option>
            {(catalogos?.comunidades ?? []).map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
          </Seleccion>
        </Campo>
        <Campo id="al-mp" etiqueta="Microproyecto" error={err.microproyecto_id?.message}>
          <Seleccion id="al-mp" aria-invalid={!!err.microproyecto_id} {...register("microproyecto_id", { required: "Elige el microproyecto." })}>
            <option value="">Elige…</option>
            {(catalogos?.microproyectos ?? []).map((m) => <option key={m.id} value={m.id}>{m.codigo}</option>)}
          </Seleccion>
        </Campo>
        <Campo id="al-fecha" etiqueta="Fecha de ingreso" error={err.fecha_ingreso?.message}>
          <Entrada id="al-fecha" type="date" aria-invalid={!!err.fecha_ingreso}
            {...register("fecha_ingreso", { required: "Indica la fecha." })} />
        </Campo>
        <Pie cerrar={() => alCambiar(false)} cargando={alta.isPending} texto="Dar de alta" />
      </form>
    </Dialogo>
  );
}
