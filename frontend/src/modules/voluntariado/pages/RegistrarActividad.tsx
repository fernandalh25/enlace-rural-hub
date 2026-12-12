import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, ClipboardCheck, RotateCcw, Search, UserCheck, UserX } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorApi } from "@/api/cliente";
import type { CodigoTipo, ElementoLote, ElementoListado, LoteRegistrado } from "@/api/tipos";
import { borradores } from "@/auth/borradores";
import { useYo } from "@/auth/sesion";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { Campo, Entrada, Seleccion } from "@/components/ui/campo";
import { Cargando, ErrorCarga, Vacio } from "@/components/ui/estados";
import { Tarjeta } from "@/components/ui/tarjeta";
import { cn } from "@/utils/cn";
import { fecha, hoyISO, puntos } from "@/utils/formato";
import { catalogosQuery, participantesQuery } from "../services/consultas";
import { useEnvioLote } from "../services/lotes";
import { ACTIVIDADES, DIAS_FASE_MAX, estimar, minimoFecha, tipoDe, validarFechaActividad } from "../services/reglas";

type Estado = "sin" | "asistio" | "falto";
interface Marca {
  estado: Estado;
  dias: number;
}
interface Borrador {
  descripcion: string;
  tipo: CodigoTipo;
  fecha: string;
  marcas: Record<number, Marca>;
}

const CLAVE_BORRADOR = "registro-lote";
const VACIO: Borrador = { descripcion: "", tipo: "BRIGADA_SIMPLE", fecha: "", marcas: {} };

export function RegistrarActividad() {
  const yo = useYo();
  const catalogos = useQuery(catalogosQuery());
  const personas = useQuery(participantesQuery());
  const envio = useEnvioLote();

  // Si la sesión venció a media captura, se recupera el borrador (solo de la misma persona).
  const [b, setB] = useState<Borrador>(() => borradores.leer<Borrador>(yo.usuario_id, CLAVE_BORRADOR) ?? VACIO);
  const [paso, setPaso] = useState<"captura" | "revision" | "listo">("captura");
  const [erroresDatos, setErroresDatos] = useState<Record<string, string>>({});
  const [resultado, setResultado] = useState<LoteRegistrado | null>(null);
  const [enviados, setEnviados] = useState<ElementoLote[]>([]);
  const [filtro, setFiltro] = useState({ busqueda: "", comunidad: "", microproyecto: "" });

  useEffect(() => {
    if (paso !== "listo") borradores.guardar(yo.usuario_id, CLAVE_BORRADOR, b);
  }, [b, paso, yo.usuario_id]);

  const actividad = ACTIVIDADES.find((a) => a.tipo === b.tipo)!;
  const esFase = b.tipo === "FASE_CONTACTO";
  const todos = personas.data ?? [];
  const visibles = useMemo(() => {
    const q = filtro.busqueda.trim().toLocaleLowerCase("es");
    return todos.filter(
      (p) =>
        (!q || p.nombre.toLocaleLowerCase("es").includes(q)) &&
        (!filtro.comunidad || p.comunidad === filtro.comunidad) &&
        (!filtro.microproyecto || p.microproyecto === filtro.microproyecto),
    );
  }, [todos, filtro]);

  const marca = (id: number): Marca => b.marcas[id] ?? { estado: "sin", dias: 0 };
  const seleccionada = (id: number) => (esFase ? marca(id).dias > 0 : marca(id).estado !== "sin");
  const seleccionadas = todos.filter((p) => seleccionada(p.id));
  const ocultas = seleccionadas.filter((p) => !visibles.includes(p)).length;
  const marcar = (ids: number[], cambio: Partial<Marca>) =>
    setB((x) => {
      const marcas = { ...x.marcas };
      for (const id of ids) marcas[id] = { ...(marcas[id] ?? { estado: "sin", dias: 0 }), ...cambio };
      return { ...x, marcas };
    });

  /** Lo que se enviará: una fila por persona seleccionada, en orden alfabético. */
  const elementos = (): ElementoLote[] =>
    seleccionadas.map((p) =>
      esFase
        ? { integrante_id: p.id, tipo: "FASE_CONTACTO", cantidad: marca(p.id).dias }
        : { integrante_id: p.id, tipo: marca(p.id).estado === "asistio" ? b.tipo : actividad.ausencia!, cantidad: 1 },
    );
  const impacto = (p: ElementoListado) => {
    if (!seleccionada(p.id)) return null;
    const m = marca(p.id);
    if (esFase) return estimar(catalogos.data, "FASE_CONTACTO", m.dias);
    return estimar(catalogos.data, m.estado === "asistio" ? b.tipo : actividad.ausencia!, 1);
  };

  // Errores de la API por persona (errores[].indice apunta al elemento enviado).
  const erroresPorPersona = new Map(envio.errores.map((e) => [enviados[e.indice]?.integrante_id ?? e.integrante_id, e.detalle]));

  const revisar = () => {
    const errores: Record<string, string> = {};
    if (!b.descripcion.trim()) errores.descripcion = "Escribe una descripción.";
    const f = validarFechaActividad(b.fecha, catalogos.data);
    if (f !== true) errores.fecha = f;
    if (seleccionadas.length === 0) errores.personas = esFase ? "Indica los días de al menos una persona." : "Marca al menos a una persona.";
    setErroresDatos(errores);
    if (Object.keys(errores).length === 0) setPaso("revision");
  };

  const guardar = async () => {
    const lista = elementos();
    setEnviados(lista);
    try {
      const r = await envio.mutateAsync({ descripcion: b.descripcion.trim(), clase: "REGISTRO", fecha_actividad: b.fecha, elementos: lista });
      setResultado(r);
      setPaso("listo");
      borradores.descartar(CLAVE_BORRADOR);
    } catch (e) {
      // 422 por persona: regresa a la captura con las filas señaladas; nada se guardó.
      if (e instanceof ErrorApi && e.estado === 422 && Array.isArray(e.cuerpo.errores)) setPaso("captura");
    }
  };

  const nueva = () => {
    envio.reiniciar(); // UUID nuevo solo después de un guardado correcto
    setB(VACIO);
    setResultado(null);
    setEnviados([]);
    setPaso("captura");
  };

  if (catalogos.isPending || personas.isPending) return <Cargando />;
  if (catalogos.isError) return <ErrorCarga error={catalogos.error} reintentar={() => catalogos.refetch()} />;
  if (personas.isError) return <ErrorCarga error={personas.error} reintentar={() => personas.refetch()} />;
  if (!catalogos.data.periodo_abierto) {
    return <Aviso tono="aviso" titulo="No hay un periodo abierto">No se pueden registrar actividades hasta que se abra un periodo.</Aviso>;
  }

  /* ----------------------------------------------------------- Guardado */
  if (paso === "listo" && resultado) {
    return (
      <Tarjeta className="mx-auto max-w-xl p-8 text-center">
        <CheckCircle2 className="mx-auto size-12 text-exito" aria-hidden />
        <h1 className="mt-4 text-2xl font-semibold">{resultado.repetido ? "Este registro ya estaba guardado" : "Actividad registrada"}</h1>
        <p className="mt-2 text-tenue">
          {resultado.repetido
            ? "La API reconoció el envío y no duplicó ningún movimiento."
            : `${b.descripcion} · ${fecha(b.fecha)} · ${resultado.movimientos.length} ${resultado.movimientos.length === 1 ? "persona" : "personas"}.`}
        </p>
        <div className="mt-6 flex justify-center gap-2">
          <Boton onClick={nueva}>Registrar otra actividad</Boton>
          <Link to="/voluntariado/integrantes"><Boton variante="secundario" tabIndex={-1}>Ver integrantes</Boton></Link>
        </div>
      </Tarjeta>
    );
  }

  const tipoInfo = tipoDe(catalogos.data, b.tipo);
  const comunidades = [...new Set(todos.map((p) => p.comunidad))].sort();
  const microproyectos = [...new Set(todos.map((p) => p.microproyecto).filter(Boolean) as string[])].sort();
  const enRevision = paso === "revision";

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-semibold">Registrar actividad</h1>
        <p className="mt-1 text-tenue">Una actividad por registro. Se guarda completo o no se guarda nada.</p>
      </div>

      {envio.isError && (
        <Aviso tono="error" titulo="No se guardó nada">
          {envio.errores.length > 0
            ? `Hay ${envio.errores.length} ${envio.errores.length === 1 ? "persona" : "personas"} con error, señaladas abajo. Corrige y vuelve a revisar.`
            : envio.error instanceof ErrorApi && envio.error.esDeRed
              ? "Se perdió la conexión. Tu captura sigue aquí; al reintentar se usa el mismo identificador, así que no se duplicará."
              : envio.error.message}
        </Aviso>
      )}

      {/* 01 Datos */}
      <Tarjeta className="p-6">
        <Encabezado numero="01" titulo="Datos de la actividad" />
        <fieldset disabled={enRevision} className="mt-4 grid gap-4 md:grid-cols-3">
          <Campo id="l-desc" etiqueta="Descripción" error={erroresDatos.descripcion}>
            <Entrada id="l-desc" maxLength={200} placeholder="Ej. Brigada Saucillo" value={b.descripcion}
              aria-invalid={!!erroresDatos.descripcion} onChange={(e) => setB({ ...b, descripcion: e.target.value })} />
          </Campo>
          <Campo id="l-tipo" etiqueta="Actividad" ayuda={tipoInfo?.puntos_por_unidad != null ? `${puntos(tipoInfo.puntos_por_unidad)} puntos por ${esFase ? "día" : "asistencia"}` : undefined}>
            <Seleccion id="l-tipo" value={b.tipo} onChange={(e) => setB({ ...b, tipo: e.target.value as CodigoTipo })}>
              {ACTIVIDADES.map((a) => <option key={a.tipo} value={a.tipo}>{tipoDe(catalogos.data, a.tipo)?.nombre ?? a.tipo}</option>)}
            </Seleccion>
          </Campo>
          <Campo id="l-fecha" etiqueta="Fecha" error={erroresDatos.fecha}
            ayuda={catalogos.data.fecha_corte ? `Posterior al ${fecha(catalogos.data.fecha_corte)} (fecha de corte).` : undefined}>
            <Entrada id="l-fecha" type="date" min={minimoFecha(catalogos.data)} max={hoyISO()} value={b.fecha}
              aria-invalid={!!erroresDatos.fecha} onChange={(e) => setB({ ...b, fecha: e.target.value })} />
          </Campo>
        </fieldset>
      </Tarjeta>

      {/* 02 Participantes */}
      {!enRevision && (
        <Tarjeta className="p-6">
          <Encabezado numero="02" titulo="Participantes" />
          <div className="mt-4 grid gap-3 md:grid-cols-[2fr_1fr_1fr]">
            <label className="relative">
              <span className="sr-only">Buscar por nombre</span>
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-tenue" aria-hidden />
              <Entrada type="search" placeholder="Buscar por nombre" className="pl-9" value={filtro.busqueda}
                onChange={(e) => setFiltro({ ...filtro, busqueda: e.target.value })} />
            </label>
            <Seleccion aria-label="Comunidad" value={filtro.comunidad} onChange={(e) => setFiltro({ ...filtro, comunidad: e.target.value })}>
              <option value="">Todas las comunidades</option>
              {comunidades.map((c) => <option key={c}>{c}</option>)}
            </Seleccion>
            <Seleccion aria-label="Microproyecto" value={filtro.microproyecto} onChange={(e) => setFiltro({ ...filtro, microproyecto: e.target.value })}>
              <option value="">Todos los microproyectos</option>
              {microproyectos.map((m) => <option key={m}>{m}</option>)}
            </Seleccion>
          </div>

          <AccionesMasivas
            esFase={esFase}
            visibles={visibles.length}
            alMarcar={(cambio) => marcar(visibles.map((p) => p.id), cambio)}
          />

          {erroresDatos.personas && <p className="mt-3 text-sm text-error" role="alert">{erroresDatos.personas}</p>}

          {visibles.length === 0 ? (
            <Vacio titulo="Nadie coincide con los filtros" />
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-sm">
                <caption className="sr-only">Participantes</caption>
                <thead className="text-left text-xs tracking-wide text-tenue uppercase">
                  <tr>
                    <th scope="col" className="py-2 pr-3 font-medium">Persona</th>
                    <th scope="col" className="px-3 py-2 font-medium">Comunidad</th>
                    <th scope="col" className="px-3 py-2 font-medium">MP</th>
                    <th scope="col" className="px-3 py-2 font-medium">{esFase ? "Días" : "Estado"}</th>
                    <th scope="col" className="py-2 pl-3 text-right font-medium">Puntos (estimado)</th>
                  </tr>
                </thead>
                <tbody>
                  {visibles.map((p) => {
                    const error = erroresPorPersona.get(p.id);
                    const valor = impacto(p);
                    return (
                      <tr key={p.id} className={cn("border-t border-borde/60", error && "bg-error-fondo")}>
                        <td className="py-2 pr-3">
                          <span className="font-medium text-bosque">{p.nombre}</span>
                          {error && <span className="block text-xs text-error" role="alert">{error}</span>}
                        </td>
                        <td className="px-3 py-2">{p.comunidad}</td>
                        <td className="px-3 py-2">{p.microproyecto ?? "—"}</td>
                        <td className="px-3 py-2">
                          {esFase ? (
                            <Entrada type="number" min={0} max={DIAS_FASE_MAX} step={1} className="h-8 w-20"
                              aria-label={`Días de ${p.nombre}`} value={marca(p.id).dias || ""} placeholder="0"
                              onChange={(e) => marcar([p.id], { dias: Math.min(DIAS_FASE_MAX, Math.max(0, Math.trunc(Number(e.target.value) || 0))) })} />
                          ) : (
                            <SelectorEstado nombre={p.nombre} valor={marca(p.id).estado} alCambiar={(estado) => marcar([p.id], { estado })} />
                          )}
                        </td>
                        <td className="py-2 pl-3 text-right tabular-nums">
                          {valor == null ? <span className="text-tenue">—</span> : `${valor > 0 ? "+" : ""}${puntos(valor)}`}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-borde/60 pt-4">
            <p className="text-sm">
              <strong>{seleccionadas.length}</strong> {seleccionadas.length === 1 ? "persona seleccionada" : "personas seleccionadas"}
              {ocultas > 0 && <span className="text-tenue"> ({ocultas} {ocultas === 1 ? "oculta" : "ocultas"} por los filtros)</span>}
            </p>
            <Boton onClick={revisar}><ClipboardCheck className="size-4" aria-hidden /> Revisar registro</Boton>
          </div>
        </Tarjeta>
      )}

      {/* 03 Revisión */}
      {enRevision && (
        <Tarjeta className="p-6">
          <Encabezado numero="03" titulo="Confirmación" />
          <dl className="mt-4 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-[auto_1fr]">
            <dt className="text-tenue">Actividad</dt><dd>{tipoInfo?.nombre}</dd>
            <dt className="text-tenue">Descripción</dt><dd>{b.descripcion}</dd>
            <dt className="text-tenue">Fecha</dt><dd>{fecha(b.fecha)}</dd>
            <dt className="text-tenue">Personas</dt>
            <dd>
              {seleccionadas.length}
              {!esFase && (() => {
                const a = seleccionadas.filter((p) => marca(p.id).estado === "asistio").length;
                return ` (${a} ${a === 1 ? "asistió" : "asistieron"}, ${seleccionadas.length - a} ${seleccionadas.length - a === 1 ? "faltó" : "faltaron"})`;
              })()}
            </dd>
          </dl>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Impacto por persona</caption>
              <thead className="text-left text-xs tracking-wide text-tenue uppercase">
                <tr>
                  <th scope="col" className="py-2 pr-3 font-medium">Persona</th>
                  <th scope="col" className="px-3 py-2 font-medium">Registro</th>
                  <th scope="col" className="py-2 pl-3 text-right font-medium">Puntos (estimado)</th>
                </tr>
              </thead>
              <tbody>
                {seleccionadas.map((p) => {
                  const valor = impacto(p);
                  return (
                    <tr key={p.id} className="border-t border-borde/60">
                      <td className="py-2 pr-3">{p.nombre}</td>
                      <td className="px-3 py-2">
                        {esFase ? `${marca(p.id).dias} ${marca(p.id).dias === 1 ? "día" : "días"}` : marca(p.id).estado === "asistio" ? "Asistió" : "Faltó"}
                      </td>
                      <td className="py-2 pl-3 text-right tabular-nums">{valor == null ? "—" : `${valor > 0 ? "+" : ""}${puntos(valor)}`}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-xs text-tenue">El impacto es informativo: la API valida y calcula el resultado definitivo.</p>
          <div className="mt-6 flex flex-wrap justify-end gap-2">
            <Boton variante="secundario" onClick={() => setPaso("captura")} disabled={envio.isPending}>
              <ArrowLeft className="size-4" aria-hidden /> Corregir
            </Boton>
            <Boton onClick={guardar} cargando={envio.isPending}>
              {envio.isError && !(envio.errores.length > 0) ? "Reintentar guardado" : "Guardar registro"}
            </Boton>
          </div>
        </Tarjeta>
      )}
    </div>
  );
}

function Encabezado({ numero, titulo }: { numero: string; titulo: string }) {
  return (
    <h2 className="flex items-center gap-3 text-lg font-semibold">
      <span className="grid size-8 place-items-center rounded-full bg-destacado font-titulo text-sm text-bosque">{numero}</span>
      {titulo}
    </h2>
  );
}

const OPCIONES: { valor: Estado; texto: string }[] = [
  { valor: "sin", texto: "Sin registrar" },
  { valor: "asistio", texto: "Asistió" },
  { valor: "falto", texto: "Faltó" },
];

function SelectorEstado({ nombre, valor, alCambiar }: { nombre: string; valor: Estado; alCambiar: (e: Estado) => void }) {
  return (
    <div role="radiogroup" aria-label={`Estado de ${nombre}`} className="inline-flex rounded-lg border border-borde bg-crema p-0.5">
      {OPCIONES.map((o) => (
        <button
          key={o.valor}
          type="button"
          role="radio"
          aria-checked={valor === o.valor}
          onClick={() => alCambiar(o.valor)}
          className={cn(
            "cursor-pointer rounded-md px-2.5 py-1 text-xs font-medium whitespace-nowrap",
            valor === o.valor
              ? o.valor === "asistio"
                ? "bg-exito text-white"
                : o.valor === "falto"
                  ? "bg-error text-white"
                  : "bg-superficie text-texto shadow-sm"
              : "text-tenue hover:text-texto",
          )}
        >
          {o.texto}
        </button>
      ))}
    </div>
  );
}

function AccionesMasivas({ esFase, visibles, alMarcar }: { esFase: boolean; visibles: number; alMarcar: (c: Partial<Marca>) => void }) {
  const [dias, setDias] = useState(1);
  const sufijo = `(${visibles} ${visibles === 1 ? "visible" : "visibles"})`;
  return (
    <div className="mt-4 flex flex-wrap items-center gap-2 rounded-lg bg-crema px-3 py-2">
      <span className="text-xs text-tenue">Aplicar a las personas visibles {sufijo}:</span>
      {esFase ? (
        <>
          <Entrada type="number" min={1} max={DIAS_FASE_MAX} className="h-8 w-20" aria-label="Días para las personas visibles"
            value={dias} onChange={(e) => setDias(Math.min(DIAS_FASE_MAX, Math.max(1, Math.trunc(Number(e.target.value) || 1))))} />
          <Boton tamano="sm" variante="secundario" disabled={!visibles} onClick={() => alMarcar({ dias })}>Asignar {dias} {dias === 1 ? "día" : "días"}</Boton>
          <Boton tamano="sm" variante="fantasma" disabled={!visibles} onClick={() => alMarcar({ dias: 0 })}><RotateCcw className="size-4" aria-hidden /> Quitar</Boton>
        </>
      ) : (
        <>
          <Boton tamano="sm" variante="secundario" disabled={!visibles} onClick={() => alMarcar({ estado: "asistio" })}><UserCheck className="size-4" aria-hidden /> Asistieron</Boton>
          <Boton tamano="sm" variante="secundario" disabled={!visibles} onClick={() => alMarcar({ estado: "falto" })}><UserX className="size-4" aria-hidden /> Faltaron</Boton>
          <Boton tamano="sm" variante="fantasma" disabled={!visibles} onClick={() => alMarcar({ estado: "sin" })}><RotateCcw className="size-4" aria-hidden /> Sin registrar</Boton>
        </>
      )}
    </div>
  );
}
