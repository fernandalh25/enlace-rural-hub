import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { ErrorApi } from "@/api/cliente";
import type { CodigoTipo, Movimiento } from "@/api/tipos";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { AreaTexto, Campo, Entrada, Seleccion } from "@/components/ui/campo";
import { Dialogo } from "@/components/ui/dialogo";
import { fecha, hoyISO, puntos } from "@/utils/formato";
import { catalogosQuery } from "../services/consultas";
import { useEnvioLote, useReverso } from "../services/lotes";
import { DIAS_FASE_MAX, estimar, minimoFecha, validarFechaActividad } from "../services/reglas";

const mensaje = (e: unknown) => (e instanceof ErrorApi ? e.message : "No se pudo guardar.");

function Pie({ cancelar, cargando, texto, variante }: { cancelar: () => void; cargando: boolean; texto: string; variante?: "peligro" }) {
  return (
    <div className="mt-6 flex justify-end gap-2">
      <Boton variante="secundario" onClick={cancelar} disabled={cargando}>Cancelar</Boton>
      <Boton type="submit" cargando={cargando} variante={variante ?? "primario"}>{texto}</Boton>
    </div>
  );
}

/* ------------------------------------------------------------ Registro individual */

interface DatosRegistro {
  tipo: CodigoTipo;
  cantidad: number;
  fecha: string;
  descripcion: string;
}

export function DialogoRegistro({ abierto, alCambiar, integrante }: { abierto: boolean; alCambiar: (a: boolean) => void; integrante: { id: number; nombre: string } }) {
  const { data: catalogos } = useQuery(catalogosQuery());
  const envio = useEnvioLote();
  const { register, handleSubmit, watch, formState, reset } = useForm<DatosRegistro>({
    defaultValues: { tipo: "BRIGADA_SIMPLE", cantidad: 1, fecha: "", descripcion: "" },
  });
  useEffect(() => {
    if (abierto) { reset(); envio.reiniciar(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [abierto]);
  const tipo = watch("tipo");
  const cantidad = Number(watch("cantidad")) || 0;
  const tipos = catalogos?.tipos_movimiento.filter((t) => t.codigo !== "AJUSTE_PUNTOS") ?? [];
  const esFase = tipo === "FASE_CONTACTO";
  const estimado = estimar(catalogos, tipo, cantidad);

  const enviar = handleSubmit(async (d) => {
    await envio.mutateAsync({
      descripcion: d.descripcion.trim(),
      clase: "REGISTRO",
      fecha_actividad: d.fecha,
      elementos: [{ integrante_id: integrante.id, tipo: d.tipo, cantidad: Number(d.cantidad) }],
    }).then(() => alCambiar(false)).catch(() => {});
  });

  return (
    <Dialogo abierto={abierto} alCambiar={alCambiar} titulo="Registrar movimiento" descripcion={`Una actividad para ${integrante.nombre}.`}>
      <form onSubmit={enviar} className="flex flex-col gap-4" noValidate>
        {envio.isError && <Aviso tono="error">{envio.errores[0]?.detalle ?? mensaje(envio.error)}</Aviso>}
        <Campo id="r-tipo" etiqueta="Actividad">
          <Seleccion id="r-tipo" {...register("tipo")}>
            {tipos.map((t) => <option key={t.codigo} value={t.codigo}>{t.nombre}</option>)}
          </Seleccion>
        </Campo>
        <Campo
          id="r-cantidad"
          etiqueta={esFase ? "Días de fase de contacto" : "Cantidad"}
          error={formState.errors.cantidad?.message}
          ayuda={esFase ? `De 1 a ${DIAS_FASE_MAX} días (máximo ${DIAS_FASE_MAX} en el año).` : "Número de veces. Las ausencias también se registran en positivo."}
        >
          <Entrada
            id="r-cantidad"
            type="number"
            min={1}
            max={esFase ? DIAS_FASE_MAX : undefined}
            step={1}
            aria-invalid={!!formState.errors.cantidad}
            {...register("cantidad", {
              required: "Indica la cantidad.",
              validate: (v) => {
                const n = Number(v);
                if (!Number.isInteger(n) || n < 1) return "Debe ser un número entero mayor que 0.";
                if (esFase && n > DIAS_FASE_MAX) return `Máximo ${DIAS_FASE_MAX} días.`;
                return true;
              },
            })}
          />
        </Campo>
        <Campo id="r-fecha" etiqueta="Fecha de la actividad" error={formState.errors.fecha?.message}
          ayuda={catalogos?.fecha_corte ? `Posterior al ${fecha(catalogos.fecha_corte)} (fecha de corte).` : undefined}>
          <Entrada id="r-fecha" type="date" min={minimoFecha(catalogos)} max={hoyISO()} aria-invalid={!!formState.errors.fecha}
            {...register("fecha", { validate: (v) => validarFechaActividad(v, catalogos) })} />
        </Campo>
        <Campo id="r-desc" etiqueta="Descripción" error={formState.errors.descripcion?.message}>
          <Entrada id="r-desc" placeholder="Ej. Brigada Saucillo" maxLength={200} aria-invalid={!!formState.errors.descripcion}
            {...register("descripcion", { validate: (v) => v.trim() !== "" || "Escribe una descripción." })} />
        </Campo>
        {estimado != null && cantidad > 0 && (
          <p className="rounded-lg bg-destacado px-3 py-2 text-sm">
            Impacto estimado: <strong className="tabular-nums">{estimado > 0 ? "+" : ""}{puntos(estimado)}</strong> puntos
            {estimado < 0 ? " (aumenta lo que debe)." : " (reduce lo que debe)."}
          </p>
        )}
        <Pie cancelar={() => alCambiar(false)} cargando={envio.isPending} texto="Guardar" />
      </form>
    </Dialogo>
  );
}

/* ------------------------------------------------------------ Ajuste */

interface DatosAjuste {
  sentido: "reducir" | "aumentar";
  cantidad: string;
  motivo: string;
}

export function DialogoAjuste({ abierto, alCambiar, integrante }: { abierto: boolean; alCambiar: (a: boolean) => void; integrante: { id: number; nombre: string } }) {
  const envio = useEnvioLote();
  const { register, handleSubmit, watch, formState, reset } = useForm<DatosAjuste>({
    defaultValues: { sentido: "reducir", cantidad: "", motivo: "" },
  });
  useEffect(() => {
    if (abierto) { reset(); envio.reiniciar(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [abierto]);
  const sentido = watch("sentido");
  const valor = Number(watch("cantidad")) || 0;

  const enviar = handleSubmit(async (d) => {
    const n = Number(d.cantidad);
    // AJUSTE_PUNTOS vale 1 punto por unidad: positivo reduce lo que debe.
    await envio.mutateAsync({
      descripcion: "Ajuste de puntos",
      clase: "AJUSTE",
      motivo: d.motivo.trim(),
      elementos: [{ integrante_id: integrante.id, tipo: "AJUSTE_PUNTOS", cantidad: d.sentido === "reducir" ? n : -n }],
    }).then(() => alCambiar(false)).catch(() => {});
  });

  return (
    <Dialogo abierto={abierto} alCambiar={alCambiar} titulo="Ajuste de puntos" descripcion={`Corrección para ${integrante.nombre}. Queda en el historial con su motivo.`}>
      <form onSubmit={enviar} className="flex flex-col gap-4" noValidate>
        {envio.isError && <Aviso tono="error">{envio.errores[0]?.detalle ?? mensaje(envio.error)}</Aviso>}
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium">Tipo de ajuste</legend>
          <label className="flex items-center gap-2 text-sm"><input type="radio" value="reducir" {...register("sentido")} /> Reducir lo que debe</label>
          <label className="flex items-center gap-2 text-sm"><input type="radio" value="aumentar" {...register("sentido")} /> Aumentar lo que debe</label>
        </fieldset>
        <Campo id="a-cantidad" etiqueta="Puntos" error={formState.errors.cantidad?.message} ayuda="Hasta 2 decimales.">
          <Entrada id="a-cantidad" type="number" min={0.01} step={0.01} aria-invalid={!!formState.errors.cantidad}
            {...register("cantidad", {
              validate: (v) => {
                const n = Number(v);
                if (!v || !(n > 0)) return "Indica una cantidad mayor que 0.";
                if (Math.round(n * 100) !== n * 100) return "Máximo 2 decimales.";
                return true;
              },
            })} />
        </Campo>
        <Campo id="a-motivo" etiqueta="Motivo" error={formState.errors.motivo?.message}>
          <AreaTexto id="a-motivo" maxLength={500} aria-invalid={!!formState.errors.motivo}
            {...register("motivo", { validate: (v) => v.trim() !== "" || "El motivo es obligatorio." })} />
        </Campo>
        {valor > 0 && (
          <p className="rounded-lg bg-destacado px-3 py-2 text-sm">
            Lo que debe {sentido === "reducir" ? "bajará" : "subirá"} <strong className="tabular-nums">{puntos(valor)}</strong> puntos.
          </p>
        )}
        <Pie cancelar={() => alCambiar(false)} cargando={envio.isPending} texto="Guardar ajuste" />
      </form>
    </Dialogo>
  );
}

/* ------------------------------------------------------------ Reverso */

export function DialogoReverso({ movimiento, alCerrar }: { movimiento: Movimiento | null; alCerrar: () => void }) {
  const reverso = useReverso();
  const [motivo, setMotivo] = useState("");
  const [confirmado, setConfirmado] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setMotivo(""); setConfirmado(false); setError(null); reverso.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [movimiento?.id]);
  if (!movimiento) return null;

  const enviar = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!motivo.trim()) return setError("El motivo es obligatorio.");
    setError(null);
    try {
      await reverso.mutateAsync({ id: movimiento.id, motivo: motivo.trim() });
      alCerrar();
    } catch (err) {
      setError(mensaje(err));
    }
  };

  return (
    <Dialogo abierto alCambiar={(a) => !a && alCerrar()} titulo="Revertir movimiento"
      descripcion="Se registra un movimiento contrario. El original no se borra y el reverso no se puede revertir.">
      <form onSubmit={enviar} className="flex flex-col gap-4" noValidate>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 rounded-lg bg-crema px-4 py-3 text-sm">
          <dt className="text-tenue">Actividad</dt><dd>{movimiento.tipo_nombre}</dd>
          <dt className="text-tenue">Fecha</dt><dd>{fecha(movimiento.fecha_actividad ?? movimiento.creado_en)}</dd>
          <dt className="text-tenue">Puntos</dt><dd className="tabular-nums">{puntos(movimiento.puntos)}</dd>
          <dt className="text-tenue">Efecto</dt>
          <dd>Lo que debe {movimiento.puntos > 0 ? "subirá" : "bajará"} {puntos(Math.abs(movimiento.puntos))} puntos.</dd>
        </dl>
        {error && <Aviso tono="error">{error}</Aviso>}
        <Campo id="v-motivo" etiqueta="Motivo">
          <AreaTexto id="v-motivo" maxLength={500} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
        </Campo>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5" checked={confirmado} onChange={(e) => setConfirmado(e.target.checked)} />
          Entiendo que el reverso es definitivo y no se puede revertir.
        </label>
        <div className="mt-2 flex justify-end gap-2">
          <Boton variante="secundario" onClick={alCerrar} disabled={reverso.isPending}>Cancelar</Boton>
          <Boton type="submit" variante="peligro" cargando={reverso.isPending} disabled={!confirmado}>Revertir</Boton>
        </div>
      </form>
    </Dialogo>
  );
}
