import { useQuery } from "@tanstack/react-query";
import { CalendarPlus, Truck } from "lucide-react";
import { useEffect, useState } from "react";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { Campo, Entrada, Seleccion } from "@/components/ui/campo";
import { Dialogo } from "@/components/ui/dialogo";
import { ListaPestanas, PanelPestana, Pestana, Pestanas } from "@/components/ui/pestanas";
import { Tarjeta } from "@/components/ui/tarjeta";
import { fecha, hoyISO } from "@/utils/formato";
import { consultas, erroresDe, mensajeError, P, useAccion, type Brigada, type Salida, type SemanaPorPagar, type TipoBrigada } from "../api";
import { $, BotonAccion, Consulta, EncabezadoPagina, Estado, Filtro, Kpi, n, SelectorPeriodo, Tabla, usePeriodo } from "../components/base";
import { usePestana } from "../components/pestana";

export function Brigadas() {
  const sel = usePeriodo();
  const p = sel.periodo ?? "";
  const brigadas = useQuery({ ...consultas.brigadas(p), enabled: !!p });
  const plan = useQuery({ ...consultas.plan(p), enabled: !!p });
  const porPagar = useQuery({ ...consultas.porPagar(p), enabled: !!p });
  const semestre = useQuery({ ...consultas.semestre(p), enabled: !!p });
  const [pestana, setPestana] = usePestana("brigadas");
  const [estado, setEstado] = useState("");
  const [programar, setProgramar] = useState(false);
  const pendientePago = (porPagar.data ?? []).reduce((s, w) => s + n(w.total), 0);
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Brigadas y transporte" descripcion="Programación de brigadas por comunidad, su realización y el pago semanal del transporte."
        acciones={<>
          <SelectorPeriodo {...sel} />
          <Boton onClick={() => setProgramar(true)} disabled={!plan.data?.length}><CalendarPlus className="size-4" aria-hidden />Programar brigada</Boton>
          {plan.data && <DialogoProgramar abierto={programar} alCambiar={setProgramar} periodo={p} lineas={plan.data} />}
        </>} />
      {plan.data && (
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Avance del plan">
          <Kpi etiqueta="Planeadas" valor={plan.data.reduce((s, l) => s + l.cantidad, 0)} detalle="Salidas del plan de transporte" />
          <Kpi etiqueta="Realizadas" valor={plan.data.reduce((s, l) => s + l.realizadas, 0)} detalle={`${plan.data.reduce((s, l) => s + l.programadas, 0)} programadas`} />
          <Kpi etiqueta="Por programar" valor={plan.data.reduce((s, l) => s + l.por_programar, 0)} detalle={`${plan.data.reduce((s, l) => s + l.canceladas, 0)} canceladas`} />
          <Kpi etiqueta="Transporte por pagar" valor={$(pendientePago)} tono={pendientePago > 0 ? "aviso" : undefined} detalle="Salidas realizadas sin pago" />
        </section>
      )}
      <Pestanas value={pestana} onValueChange={setPestana}>
        <ListaPestanas>
          <Pestana value="brigadas">Brigadas</Pestana>
          <Pestana value="transporte">Pago de transporte</Pestana>
          <Pestana value="plan">Avance del plan</Pestana>
        </ListaPestanas>
        <PanelPestana value="brigadas" className="space-y-4">
          <div className="flex justify-end">
            <Filtro etiqueta="Estado" valor={estado} alCambiar={setEstado}>
              <option value="">Todas</option>
              <option value="PROGRAMADA">Programadas</option>
              <option value="REALIZADA">Realizadas</option>
              <option value="CANCELADA">Canceladas</option>
            </Filtro>
          </div>
          <Consulta consulta={brigadas} vacio={(d) => d.length === 0 && "Todavía no hay brigadas programadas"}>
            {(d) => (
              <div className="space-y-4">
                {d.filter((b) => !estado || b.estado === estado).map((b) => <TarjetaBrigada key={b.id} b={b} cupo={semestre.data?.cupo_minimo ?? 6} />)}
              </div>
            )}
          </Consulta>
        </PanelPestana>
        <PanelPestana value="transporte"><PagoTransporte periodo={p} consulta={porPagar} /></PanelPestana>
        <PanelPestana value="plan">
          <Tarjeta className="overflow-hidden">
            <Consulta consulta={plan} vacio={(d) => d.length === 0 && "Sin plan de transporte"}>
              {(d) => (
                <Tabla titulo="Avance del plan de transporte" clave={(l) => `${l.comunidad_id}-${l.tipo_brigada}-${l.plazas}`} filas={d}
                  columnas={[
                    { titulo: "Comunidad", celda: (l) => l.comunidad },
                    { titulo: "Tipo", celda: (l) => `${l.tipo_brigada === "SIMPLE" ? "Simple" : "Doble"} · ${l.plazas} plazas` },
                    { titulo: "Planeadas", derecha: true, celda: (l) => l.cantidad },
                    { titulo: "Realizadas", derecha: true, celda: (l) => l.realizadas },
                    { titulo: "Programadas", derecha: true, celda: (l) => l.programadas },
                    { titulo: "Por programar", derecha: true, celda: (l) => l.por_programar },
                    { titulo: "Tarifa", derecha: true, celda: (l) => $(l.tarifa_vigente) },
                    { titulo: "Costo proyectado", derecha: true, celda: (l) => $(l.costo_proyectado) },
                  ]} />
              )}
            </Consulta>
          </Tarjeta>
        </PanelPestana>
      </Pestanas>
    </div>
  );
}

function TarjetaBrigada({ b, cupo }: { b: Brigada; cupo: number }) {
  return (
    <Tarjeta className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-2 px-5 pt-5">
        <div>
          <h2 className="text-lg font-semibold">{b.nombre}</h2>
          <p className="text-xs text-tenue">{fecha(b.fecha_inicio)}{b.fecha_fin !== b.fecha_inicio ? ` a ${fecha(b.fecha_fin)}` : ""}</p>
        </div>
        <Estado valor={b.estado} />
      </div>
      {b.advertencias.map((a) => <Aviso key={a} tono="aviso" className="mx-5 mt-3">{a}</Aviso>)}
      <Tabla titulo={`Salidas de ${b.nombre}`} clave={(s) => s.id} filas={b.salidas}
        columnas={[
          { titulo: "Comunidad", celda: (s) => <>{s.comunidad}<span className="block text-xs text-tenue">{s.tipo_brigada === "SIMPLE" ? "Simple" : "Doble"} · {s.plazas} plazas · {fecha(s.fecha_salida)}</span></> },
          { titulo: "Participantes", derecha: true, celda: (s) => <>{s.participantes ?? "—"}<span className="block text-xs text-tenue">{s.personas_con_puntos} con puntos</span></> },
          { titulo: "Costo", derecha: true, celda: (s) => <>{$(s.costo_real ?? s.costo_previsto)}<span className="block text-xs text-tenue">{s.costo_real ? "real" : s.precio_confirmado ? "confirmado" : "previsto"}</span></> },
          { titulo: "Estado", celda: (s) => <div className="flex flex-col items-start gap-1"><Estado valor={s.estado} />{s.pagada && <Estado valor="PAGADO" texto="Pagada" />}{s.excepcion_cupo_motivo && <span className="text-xs text-aviso">Excepción de cupo</span>}{s.motivo_cancelacion && <span className="text-xs text-tenue">{s.motivo_cancelacion}</span>}</div> },
          { titulo: "", celda: (s) => s.estado === "PROGRAMADA" ? <AccionesSalida s={s} cupo={cupo} /> : null },
        ]} />
    </Tarjeta>
  );
}

function AccionesSalida({ s, cupo }: { s: Salida; cupo: number }) {
  return (
    <div className="flex flex-wrap justify-end gap-2">
      <BotonAccion texto="Realizada" variante="primario" titulo={`Realizar salida a ${s.comunidad}`} textoBoton="Marcar como realizada"
        descripcion={`Cupo mínimo: ${cupo} participantes. Con menos, indica el motivo de la excepción o cancélala. Los puntos se registran en Voluntariado.`}
        campos={[
          { nombre: "participantes", etiqueta: "Participantes", tipo: "entero", requerido: true, min: 0, inicial: String(s.participantes ?? "") },
          { nombre: "costo_real", etiqueta: "Costo real", tipo: "dinero", ayuda: `Sin valor: ${$(s.costo_previsto)}.` },
          { nombre: "excepcion_motivo", etiqueta: "Motivo de la excepción de cupo", tipo: "area", visible: (v) => v.participantes !== "" && Number(v.participantes) < cupo },
        ]}
        accion={(v) => ({ ruta: `${P}/salidas/${s.id}/realizacion`, cuerpo: { version: s.version, participantes: Number(v.participantes), costo_real: v.costo_real || null, excepcion_motivo: v.excepcion_motivo || null } })} />
      <BotonAccion texto="Precio" titulo="Confirmar precio con el proveedor" textoBoton="Confirmar"
        descripcion="Fija el precio acordado; una tarifa nueva ya no lo cambia."
        campos={[
          { nombre: "costo", etiqueta: "Precio acordado", tipo: "dinero", ayuda: `Sin valor: ${$(s.costo_previsto)}.` },
          { nombre: "motivo", etiqueta: "Motivo", tipo: "area", visible: () => s.precio_confirmado, requerido: s.precio_confirmado },
        ]}
        accion={(v) => ({ ruta: `${P}/salidas/${s.id}/precio`, cuerpo: { version: s.version, costo: v.costo || null, motivo: v.motivo || null } })} />
      <BotonAccion texto="Editar" variante="fantasma" titulo={`Editar salida a ${s.comunidad}`} textoBoton="Guardar"
        campos={[
          { nombre: "fecha_salida", etiqueta: "Salida", tipo: "fecha", requerido: true, inicial: s.fecha_salida },
          { nombre: "fecha_regreso", etiqueta: "Regreso", tipo: "fecha", requerido: true, inicial: s.fecha_regreso },
          { nombre: "participantes", etiqueta: "Participantes confirmados", tipo: "entero", min: 0, inicial: String(s.participantes ?? "") },
        ]}
        accion={(v) => ({ ruta: `${P}/salidas/${s.id}`, metodo: "PATCH", cuerpo: { version: s.version, fecha_salida: v.fecha_salida, fecha_regreso: v.fecha_regreso, participantes: v.participantes === "" ? null : Number(v.participantes) } })} />
      <BotonAccion texto="Cancelar" variante="fantasma" titulo={`Cancelar salida a ${s.comunidad}`} peligro textoBoton="Cancelar salida"
        descripcion="Solo esta comunidad; las demás salidas de la brigada siguen."
        campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
        accion={(v) => ({ ruta: `${P}/salidas/${s.id}/cancelacion`, cuerpo: { version: s.version, motivo: v.motivo } })} />
    </div>
  );
}

interface FilaSalida { comunidad_id: number; activa: boolean; fecha_salida: string }

function DialogoProgramar({ abierto, alCambiar, periodo, lineas }: { abierto: boolean; alCambiar: (a: boolean) => void; periodo: string; lineas: { comunidad_id: number; comunidad: string; tipo_brigada: TipoBrigada; plazas: number; tarifa_vigente: string | null }[] }) {
  const envio = useAccion();
  const comunidades = [...new Map(lineas.map((l) => [l.comunidad_id, l.comunidad])).entries()];
  const [nombre, setNombre] = useState("");
  const [tipo, setTipo] = useState<TipoBrigada>("SIMPLE");
  const [plazas, setPlazas] = useState(String(lineas[0]?.plazas ?? 13));
  const [filas, setFilas] = useState<FilaSalida[]>([]);
  useEffect(() => {
    if (abierto) {
      setNombre("");
      setTipo("SIMPLE");
      setFilas(comunidades.map(([id]) => ({ comunidad_id: id, activa: false, fecha_salida: "" })));
      envio.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [abierto]);
  const elegidas = filas.filter((f) => f.activa);
  const regreso = (d: string) => {
    if (tipo === "SIMPLE" || !d) return d;
    const f = new Date(`${d}T12:00:00`);
    f.setDate(f.getDate() + 1);
    return f.toISOString().slice(0, 10);
  };
  const tarifa = (id: number) => lineas.find((l) => l.comunidad_id === id && l.tipo_brigada === tipo && String(l.plazas) === plazas)?.tarifa_vigente;
  const listo = nombre.trim() && elegidas.length > 0 && elegidas.every((f) => f.fecha_salida);
  const errores = erroresDe(envio.error);
  return (
    <Dialogo abierto={abierto} alCambiar={alCambiar} titulo="Programar brigada" descripcion="Una salida por comunidad. Cada salida toma la tarifa vigente para su tipo y plazas." className="w-[min(92vw,40rem)]">
      <form className="flex flex-col gap-4" onSubmit={(e) => {
        e.preventDefault();
        envio.mutateAsync({ ruta: `${P}/brigadas`, idempotente: true, cuerpo: { periodo, nombre: nombre.trim(), salidas: elegidas.map((f) => ({ comunidad_id: f.comunidad_id, tipo_brigada: tipo, plazas: Number(plazas), fecha_salida: f.fecha_salida, fecha_regreso: regreso(f.fecha_salida) })) } })
          .then(() => alCambiar(false)).catch(() => {});
      }}>
        {envio.isError && <Aviso tono="error" titulo={mensajeError(envio.error)}>{errores.length > 0 && <ul className="list-disc pl-4">{errores.map((x) => <li key={x}>{x}</li>)}</ul>}</Aviso>}
        <Campo id="b-nombre" etiqueta="Nombre"><Entrada id="b-nombre" value={nombre} maxLength={200} placeholder="Ej. Brigada del 12 y 13 de septiembre" onChange={(e) => setNombre(e.target.value)} /></Campo>
        <div className="grid grid-cols-2 gap-3">
          <Campo id="b-tipo" etiqueta="Tipo">
            <Seleccion id="b-tipo" value={tipo} onChange={(e) => setTipo(e.target.value as TipoBrigada)}><option value="SIMPLE">Simple (un día)</option><option value="DOBLE">Doble (dos días)</option></Seleccion>
          </Campo>
          <Campo id="b-plazas" etiqueta="Plazas">
            <Seleccion id="b-plazas" value={plazas} onChange={(e) => setPlazas(e.target.value)}>
              {[...new Set(lineas.map((l) => l.plazas))].map((x) => <option key={x}>{x}</option>)}
            </Seleccion>
          </Campo>
        </div>
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">Comunidades</legend>
          {filas.map((f, i) => {
            const nombreComunidad = comunidades.find(([id]) => id === f.comunidad_id)?.[1];
            const t = tarifa(f.comunidad_id);
            return (
              <div key={f.comunidad_id} className="grid grid-cols-[1fr_10rem] items-center gap-3 text-sm">
                <label className="flex items-center gap-2">
                  <input type="checkbox" className="size-4 accent-bosque" checked={f.activa} disabled={!t}
                    onChange={(e) => setFilas((xs) => xs.map((x, j) => (j === i ? { ...x, activa: e.target.checked } : x)))} />
                  {nombreComunidad}<span className="text-xs text-tenue">{t ? $(t) : "sin tarifa"}</span>
                </label>
                <Entrada type="date" aria-label={`Fecha de salida a ${nombreComunidad}`} disabled={!f.activa} value={f.fecha_salida}
                  onChange={(e) => setFilas((xs) => xs.map((x, j) => (j === i ? { ...x, fecha_salida: e.target.value } : x)))} />
              </div>
            );
          })}
        </fieldset>
        <div className="mt-2 flex justify-end gap-2">
          <Boton variante="secundario" onClick={() => alCambiar(false)} disabled={envio.isPending}>Cancelar</Boton>
          <Boton type="submit" cargando={envio.isPending} disabled={!listo}>Programar</Boton>
        </div>
      </form>
    </Dialogo>
  );
}

function PagoTransporte({ periodo, consulta }: { periodo: string; consulta: { isPending: boolean; isError: boolean; error: unknown; data: SemanaPorPagar[] | undefined; refetch: () => unknown } }) {
  return (
    <Consulta consulta={consulta} vacio={(d) => d.length === 0 && "No hay salidas realizadas pendientes de pago"}>
      {(d) => (
        <div className="space-y-4">
          {d.map((w) => (
            <Tarjeta key={w.semana} className="overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-2 px-5 pt-5">
                <h2 className="text-lg font-semibold">Semana del {fecha(w.semana)}</h2>
                <div className="flex items-center gap-3">
                  <strong className="tabular-nums">{$(w.total)}</strong>
                  <BotonAccion variante="primario" icono={<Truck className="size-4" aria-hidden />} texto="Pagar la semana" titulo={`Pago de transporte: semana del ${fecha(w.semana)}`} textoBoton="Registrar pago"
                    descripcion={`${w.salidas.length} salida(s) por ${$(w.total)}. Sale de la caja central; el comprobante se adjunta después en Gastos.`}
                    confirmacion="Confirmo que el pago al proveedor ya se hizo."
                    campos={[
                      { nombre: "fecha", etiqueta: "Fecha del pago", tipo: "fecha", requerido: true, sinFuturo: true, inicial: hoyISO() },
                      { nombre: "proveedor", etiqueta: "Proveedor", tipo: "texto", requerido: true },
                      { nombre: "referencia", etiqueta: "Referencia", tipo: "texto" },
                    ]}
                    accion={(v) => ({ ruta: `${P}/transporte/pagos`, idempotente: true, cuerpo: { fecha: v.fecha, salida_ids: w.salidas.map((s) => s.id), proveedor: v.proveedor, referencia: v.referencia || null } })} />
                </div>
              </div>
              <Tabla titulo={`Salidas de la semana del ${w.semana}`} clave={(s) => s.id} filas={w.salidas}
                columnas={[
                  { titulo: "Fecha", celda: (s) => fecha(s.fecha_salida) },
                  { titulo: "Brigada", celda: (s) => s.brigada },
                  { titulo: "Comunidad", celda: (s) => `${s.comunidad} · ${s.tipo_brigada === "SIMPLE" ? "simple" : "doble"}` },
                  { titulo: "Participantes", derecha: true, celda: (s) => s.participantes ?? "—" },
                  { titulo: "Costo real", derecha: true, celda: (s) => $(s.costo_real) },
                ]} />
            </Tarjeta>
          ))}
          <p className="text-xs text-tenue">Semestre {periodo}. Una salida solo se puede pagar una vez.</p>
        </div>
      )}
    </Consulta>
  );
}
