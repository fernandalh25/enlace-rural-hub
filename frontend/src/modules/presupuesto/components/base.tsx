import { useQuery } from "@tanstack/react-query";
import { FileText, Paperclip, Search } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { useSearchParams } from "react-router-dom";
import { abrirArchivo } from "@/api/cliente";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { AreaTexto, Campo, Entrada, Seleccion } from "@/components/ui/campo";
import { Dialogo } from "@/components/ui/dialogo";
import { Cargando, ErrorCarga, Vacio } from "@/components/ui/estados";
import { Insignia } from "@/components/ui/insignia";
import { Tarjeta } from "@/components/ui/tarjeta";
import { cn } from "@/utils/cn";
import { dinero, hoyISO } from "@/utils/formato";
import { consultas, erroresDe, mensajeError, subirComprobante, useAccion, type Accion } from "../api";

// ------------------------------------------------------------------ Página

export function EncabezadoPagina({ titulo, descripcion, acciones }: { titulo: string; descripcion?: ReactNode; acciones?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-3xl font-semibold">{titulo}</h1>
        {descripcion && <p className="mt-1 text-tenue">{descripcion}</p>}
      </div>
      {acciones && <div className="flex flex-wrap items-center gap-2">{acciones}</div>}
    </div>
  );
}

/** El semestre que se consulta: el de la URL (?periodo=) o el más reciente con presupuesto. */
export function usePeriodo(): { periodo: string | undefined; cambiar: (p: string) => void; opciones: string[]; cargando: boolean; error: unknown } {
  const [params, setParams] = useSearchParams();
  const semestres = useQuery(consultas.semestres());
  const opciones = semestres.data?.map((s) => s.periodo) ?? [];
  const elegido = params.get("periodo");
  const periodo = elegido && opciones.includes(elegido) ? elegido : (semestres.data?.find((s) => s.estado_financiero === "ABIERTO") ?? semestres.data?.[0])?.periodo;
  return {
    periodo,
    opciones,
    cargando: semestres.isPending,
    error: semestres.error,
    cambiar: (p) => {
      const siguiente = new URLSearchParams(params);
      siguiente.set("periodo", p);
      setParams(siguiente, { replace: true });
    },
  };
}

export function SelectorPeriodo({ periodo, opciones, cambiar }: { periodo?: string; opciones: string[]; cambiar: (p: string) => void }) {
  if (opciones.length < 2) return periodo ? <Insignia tono="marca">Semestre {periodo}</Insignia> : null;
  return (
    <label className="flex items-center gap-2 text-sm text-tenue">
      Semestre
      <Seleccion className="h-9 w-28" value={periodo ?? ""} onChange={(e) => cambiar(e.target.value)}>
        {opciones.map((o) => <option key={o}>{o}</option>)}
      </Seleccion>
    </label>
  );
}

/** Envuelve una consulta: cargando, error con reintento y vacío. */
export function Consulta<T>({ consulta, vacio, children }: {
  consulta: { isPending: boolean; isError: boolean; error: unknown; data: T | undefined; refetch: () => unknown };
  vacio?: (d: T) => boolean | string;
  children: (d: T) => ReactNode;
}) {
  if (consulta.isPending) return <Cargando />;
  if (consulta.isError) return <ErrorCarga error={consulta.error} reintentar={() => consulta.refetch()} />;
  const d = consulta.data as T;
  const sinDatos = vacio?.(d);
  if (sinDatos) return <Vacio titulo={typeof sinDatos === "string" ? sinDatos : "Sin registros"} />;
  return <>{children(d)}</>;
}

// ------------------------------------------------------------------ Cifras

/** Tile de un KPI: etiqueta, cifra y detalle. */
export function Kpi({ etiqueta, valor, detalle, tono, className }: { etiqueta: string; valor: ReactNode; detalle?: ReactNode; tono?: "aviso" | "error" | "exito"; className?: string }) {
  return (
    <Tarjeta className={cn("px-5 py-4", className)}>
      <p className="text-sm text-tenue">{etiqueta}</p>
      <p className={cn("mt-1 font-titulo text-2xl font-semibold text-bosque", tono === "error" && "text-error", tono === "aviso" && "text-aviso")}>{valor}</p>
      {detalle && <p className="mt-1 text-xs text-tenue">{detalle}</p>}
    </Tarjeta>
  );
}

/** Medidor: lo usado contra el total, con la pista en un tono claro de la misma familia. */
export function Medidor({ valor, total, etiqueta }: { valor: number; total: number; etiqueta: string }) {
  const proporcion = total > 0 ? Math.min(1, Math.max(0, valor / total)) : 0;
  const tono = proporcion >= 1 ? "bg-error" : proporcion >= 0.85 ? "bg-aviso" : "bg-[#2e7d4f]";
  return (
    <div className="h-2 w-full rounded-full bg-salvia/60" role="meter" aria-label={etiqueta} aria-valuemin={0} aria-valuemax={total} aria-valuenow={valor}>
      <div className={cn("h-2 rounded-full", tono)} style={{ width: `${proporcion * 100}%` }} />
    </div>
  );
}

export const n = (v: string | number | null | undefined) => (v == null || v === "" ? 0 : Number(v));

// ------------------------------------------------------------------ Estados

const ESTADOS: Record<string, { texto: string; tono: "exito" | "error" | "aviso" | "neutro" | "marca" }> = {
  SIN_PAGO: { texto: "Sin pago", tono: "error" },
  PARCIAL: { texto: "Parcial", tono: "aviso" },
  LIQUIDADO: { texto: "Liquidado", tono: "exito" },
  CUOTA_CERO: { texto: "Cuota $0", tono: "neutro" },
  PAGADA: { texto: "Pagada", tono: "exito" },
  VENCIDA: { texto: "Vencida", tono: "error" },
  PENDIENTE: { texto: "Pendiente", tono: "aviso" },
  VALIDADO: { texto: "Validado", tono: "exito" },
  RECHAZADO: { texto: "Rechazado", tono: "error" },
  APROBADO: { texto: "Aprobado", tono: "marca" },
  PAGADO: { texto: "Pagado", tono: "exito" },
  COMPROBADO: { texto: "Comprobado", tono: "exito" },
  CUMPLIDO: { texto: "Cumplido", tono: "exito" },
  PROGRAMADA: { texto: "Programada", tono: "marca" },
  REALIZADA: { texto: "Realizada", tono: "exito" },
  CANCELADA: { texto: "Cancelada", tono: "neutro" },
  BORRADOR: { texto: "Borrador", tono: "neutro" },
  PUBLICADA: { texto: "Publicada", tono: "marca" },
  CERRADA: { texto: "Cerrada", tono: "neutro" },
  ABIERTO: { texto: "Abierto", tono: "exito" },
  CERRADO: { texto: "Cerrado", tono: "neutro" },
  ANULADO: { texto: "Anulado", tono: "neutro" },
};

export function Estado({ valor, texto }: { valor: string; texto?: string }) {
  const e = ESTADOS[valor] ?? { texto: valor, tono: "neutro" as const };
  return <Insignia tono={e.tono}>{texto ?? e.texto}</Insignia>;
}

export function VerArchivo({ id, texto = "Ver comprobante" }: { id: number | null; texto?: string }) {
  const [error, setError] = useState<string | null>(null);
  const [abriendo, setAbriendo] = useState(false);
  if (!id) return <span className="text-xs text-tenue">Sin archivo</span>;
  return (
    <span className="inline-flex flex-col">
      <button
        type="button"
        className="inline-flex cursor-pointer items-center gap-1 text-sm font-medium text-olivo hover:underline disabled:opacity-60"
        disabled={abriendo}
        onClick={() => {
          setError(null);
          setAbriendo(true);
          abrirArchivo(`/finanzas/archivos/${id}`).catch((e) => setError(mensajeError(e))).finally(() => setAbriendo(false));
        }}
      >
        <FileText className="size-3.5" aria-hidden /> {texto}
      </button>
      {error && <span className="text-xs text-error" role="alert">{error}</span>}
    </span>
  );
}

// ------------------------------------------------------------------ Tabla

export interface Columna<T> {
  titulo: string;
  celda: (fila: T) => ReactNode;
  derecha?: boolean;
  className?: string;
}

export function Tabla<T>({ filas, columnas, clave, titulo, vacio = "Sin registros", atenuada }: {
  filas: T[]; columnas: Columna<T>[]; clave: (f: T) => string | number; titulo: string; vacio?: string; atenuada?: boolean;
}) {
  if (filas.length === 0) return <Vacio titulo={vacio} />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">{titulo}</caption>
        <thead className="bg-crema text-left text-xs tracking-wide text-tenue uppercase">
          <tr>
            {columnas.map((c, i) => (
              <th key={i} scope="col" className={cn("px-4 py-3 font-medium whitespace-nowrap", c.derecha && "text-right")}>{c.titulo}</th>
            ))}
          </tr>
        </thead>
        <tbody className={atenuada ? "opacity-60" : undefined}>
          {filas.map((f) => (
            <tr key={clave(f)} className="border-t border-borde/60 hover:bg-crema/60">
              {columnas.map((c, i) => (
                <td key={i} className={cn("px-4 py-3 align-top", c.derecha && "text-right tabular-nums", c.className)}>{c.celda(f)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Búsqueda por texto más filtros en una fila, sobre la tabla que filtran. */
export function BarraFiltros({ busqueda, alBuscar, children, placeholder = "Buscar por nombre" }: { busqueda?: string; alBuscar?: (t: string) => void; children?: ReactNode; placeholder?: string }) {
  return (
    <div className="flex flex-wrap items-end gap-3 border-b border-borde/60 p-4">
      {alBuscar && (
        <label className="relative min-w-56 flex-1">
          <span className="sr-only">{placeholder}</span>
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-tenue" aria-hidden />
          <Entrada type="search" placeholder={placeholder} className="pl-9" value={busqueda ?? ""} onChange={(e) => alBuscar(e.target.value)} />
        </label>
      )}
      {children}
    </div>
  );
}

export function Filtro({ etiqueta, valor, alCambiar, children }: { etiqueta: string; valor: string; alCambiar: (v: string) => void; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs font-medium text-tenue">{etiqueta}</span>
      <Seleccion className="min-w-36" value={valor} onChange={(e) => alCambiar(e.target.value)}>{children}</Seleccion>
    </label>
  );
}

export const contiene = (texto: string | null | undefined, busqueda: string) =>
  !busqueda.trim() || (texto ?? "").toLocaleLowerCase("es").normalize("NFD").replace(/\p{M}/gu, "").includes(busqueda.trim().toLocaleLowerCase("es").normalize("NFD").replace(/\p{M}/gu, ""));

// ------------------------------------------------------------------ Formularios

export type TipoCampo = "texto" | "dinero" | "dineroConSigno" | "fecha" | "entero" | "seleccion" | "area" | "archivo" | "casilla";

export interface CampoForm {
  nombre: string;
  etiqueta: string;
  tipo: TipoCampo;
  requerido?: boolean;
  ayuda?: ReactNode;
  opciones?: { valor: string; texto: string }[];
  inicial?: string | boolean;
  min?: number;
  max?: number;
  /** Fechas: sin fechas futuras (pagos y gastos). */
  sinFuturo?: boolean;
  /** Solo se muestra si devuelve true con los valores actuales. */
  visible?: (v: Record<string, string>) => boolean;
}

export type Valores = Record<string, string> & { __archivo?: never };

/**
 * Diálogo con un formulario simple. `accion` arma la solicitud a partir de los valores
 * (los archivos ya subidos llegan como su id). Muestra los errores de la API y se cierra
 * al guardar.
 */
export function DialogoAccion({ abierto, alCambiar, titulo, descripcion, campos, accion, textoBoton = "Guardar", peligro, alTerminar, children, confirmacion }: {
  abierto: boolean;
  alCambiar: (a: boolean) => void;
  titulo: string;
  descripcion?: ReactNode;
  campos: CampoForm[];
  accion: (v: Record<string, string>) => Accion | null;
  textoBoton?: string;
  peligro?: boolean;
  alTerminar?: (respuesta: unknown) => void;
  children?: ReactNode;
  /** Texto que se pide aceptar antes de guardar (acciones que no se deshacen). */
  confirmacion?: string;
}) {
  const envio = useAccion();
  const [archivos, setArchivos] = useState<Record<string, File | null>>({});
  const [subiendo, setSubiendo] = useState(false);
  const [errorLocal, setErrorLocal] = useState<string | null>(null);
  const [aceptado, setAceptado] = useState(false);
  const iniciales = useMemo(
    () => Object.fromEntries(campos.map((c) => [c.nombre, c.inicial ?? (c.tipo === "fecha" ? hoyISO() : c.tipo === "casilla" ? false : "")])),
    [campos],
  );
  const { register, handleSubmit, reset, watch, formState } = useForm<Record<string, string>>({ defaultValues: iniciales as Record<string, string> });
  useEffect(() => {
    if (abierto) {
      reset(iniciales as Record<string, string>);
      setArchivos({});
      setErrorLocal(null);
      setAceptado(false);
      envio.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [abierto]);
  const valores = watch();

  const enviar = handleSubmit(async (v) => {
    setErrorLocal(null);
    const datos: Record<string, string> = { ...v };
    try {
      setSubiendo(true);
      for (const c of campos) {
        if (c.tipo !== "archivo" || (c.visible && !c.visible(v))) continue;
        const archivo = archivos[c.nombre];
        if (!archivo) {
          if (c.requerido) throw new Error(`Adjunta ${c.etiqueta.toLowerCase()}.`);
          continue;
        }
        datos[c.nombre] = String((await subirComprobante(archivo)).id);
      }
    } catch (e) {
      setErrorLocal(e instanceof Error && !("estado" in e) ? e.message : mensajeError(e));
      return;
    } finally {
      setSubiendo(false);
    }
    const solicitud = accion(datos);
    if (!solicitud) return;
    await envio.mutateAsync(solicitud).then((r) => {
      alTerminar?.(r);
      alCambiar(false);
    }).catch(() => {});
  });

  const erroresApi = erroresDe(envio.error);
  return (
    <Dialogo abierto={abierto} alCambiar={alCambiar} titulo={titulo} descripcion={descripcion}>
      <form onSubmit={enviar} className="flex flex-col gap-4" noValidate>
        {(envio.isError || errorLocal) && (
          <Aviso tono="error" titulo={errorLocal ?? mensajeError(envio.error)}>
            {erroresApi.length > 0 && <ul className="list-disc pl-4">{erroresApi.map((e) => <li key={e}>{e}</li>)}</ul>}
          </Aviso>
        )}
        {children}
        {campos.filter((c) => !c.visible || c.visible(valores)).map((c) => {
          const id = `f-${c.nombre}`;
          const error = formState.errors[c.nombre]?.message as string | undefined;
          const reglas = {
            required: c.requerido && c.tipo !== "archivo" && c.tipo !== "casilla" ? "Este dato es obligatorio." : false,
            validate: (x: string) => {
              if (c.tipo === "dinero" && x !== "" && !/^\d+(\.\d{1,2})?$/.test(x.trim())) return "Usa un importe con hasta dos decimales.";
              if (c.tipo === "dinero" && x !== "" && c.min !== undefined && Number(x) < c.min) return `Debe ser al menos ${c.min}.`;
              if (c.tipo === "dineroConSigno" && x !== "" && !/^-?\d+(\.\d{1,2})?$/.test(x.trim())) return "Usa un importe con signo y hasta dos decimales.";
              if (c.tipo === "entero" && x !== "" && !/^\d+$/.test(String(x))) return "Usa un número entero.";
              if (c.tipo === "fecha" && c.sinFuturo && x > hoyISO()) return "No puede ser una fecha futura.";
              return true;
            },
          };
          if (c.tipo === "casilla") {
            return (
              <label key={c.nombre} className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="size-4 accent-bosque" {...register(c.nombre)} /> {c.etiqueta}
              </label>
            );
          }
          return (
            <Campo key={c.nombre} id={id} etiqueta={c.etiqueta + (c.requerido ? "" : " (opcional)")} error={error} ayuda={c.ayuda}>
              {c.tipo === "seleccion" ? (
                <Seleccion id={id} aria-invalid={!!error} {...register(c.nombre, reglas)}>
                  {c.opciones?.map((o) => <option key={o.valor} value={o.valor}>{o.texto}</option>)}
                </Seleccion>
              ) : c.tipo === "area" ? (
                <AreaTexto id={id} maxLength={500} aria-invalid={!!error} {...register(c.nombre, reglas)} />
              ) : c.tipo === "archivo" ? (
                <SelectorArchivo id={id} archivo={archivos[c.nombre] ?? null} alElegir={(f) => setArchivos((a) => ({ ...a, [c.nombre]: f }))} />
              ) : (
                <Entrada
                  id={id}
                  aria-invalid={!!error}
                  type={c.tipo === "fecha" ? "date" : c.tipo === "entero" ? "number" : "text"}
                  inputMode={c.tipo.startsWith("dinero") ? "decimal" : undefined}
                  min={c.tipo === "entero" ? c.min : undefined}
                  max={c.tipo === "fecha" && c.sinFuturo ? hoyISO() : c.max}
                  maxLength={c.tipo === "texto" ? 200 : undefined}
                  {...register(c.nombre, reglas)}
                />
              )}
            </Campo>
          );
        })}
        {confirmacion && (
          <label className="flex items-start gap-2 rounded-lg bg-aviso-fondo px-3 py-2 text-sm">
            <input type="checkbox" className="mt-0.5 size-4 accent-bosque" checked={aceptado} onChange={(e) => setAceptado(e.target.checked)} />
            {confirmacion}
          </label>
        )}
        <div className="mt-2 flex justify-end gap-2">
          <Boton variante="secundario" onClick={() => alCambiar(false)} disabled={envio.isPending || subiendo}>Cancelar</Boton>
          <Boton type="submit" variante={peligro ? "peligro" : "primario"} cargando={envio.isPending || subiendo} disabled={!!confirmacion && !aceptado}>
            {textoBoton}
          </Boton>
        </div>
      </form>
    </Dialogo>
  );
}

const TIPOS_ARCHIVO = "application/pdf,image/jpeg,image/png,image/webp";

function SelectorArchivo({ id, archivo, alElegir }: { id: string; archivo: File | null; alElegir: (f: File | null) => void }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-borde bg-crema/50 px-3 py-3 text-sm hover:bg-destacado">
        <Paperclip className="size-4 text-olivo" aria-hidden />
        {archivo ? <span className="truncate">{archivo.name}</span> : <span className="text-tenue">Elegir archivo (PDF, JPG, PNG o WebP; hasta 10 MB)</span>}
      </label>
      <input id={id} type="file" accept={TIPOS_ARCHIVO} className="sr-only" onChange={(e) => alElegir(e.target.files?.[0] ?? null)} />
    </div>
  );
}

/** Un botón que abre un DialogoAccion. */
export function BotonAccion({ texto, icono, variante = "secundario", tamano = "sm", disabled, ...dialogo }: Omit<Parameters<typeof DialogoAccion>[0], "abierto" | "alCambiar"> & {
  texto: ReactNode; icono?: ReactNode; variante?: "primario" | "secundario" | "suave" | "fantasma" | "peligro"; tamano?: "sm" | "md"; disabled?: boolean;
}) {
  const [abierto, setAbierto] = useState(false);
  return (
    <>
      <Boton variante={variante} tamano={tamano} onClick={() => setAbierto(true)} disabled={disabled}>
        {icono}
        {texto}
      </Boton>
      <DialogoAccion abierto={abierto} alCambiar={setAbierto} {...dialogo} />
    </>
  );
}

/** Lista de definición compacta para resúmenes. */
export function Datos({ filas }: { filas: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
      {filas.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-tenue">{k}</dt>
          <dd className="text-right font-medium tabular-nums">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export const $ = dinero;
