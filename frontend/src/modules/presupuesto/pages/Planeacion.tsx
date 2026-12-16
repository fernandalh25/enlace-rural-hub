import { useMutation, useQuery } from "@tanstack/react-query";
import { FlaskConical, Plus, RotateCcw, Trash2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "@/api/cliente";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { Campo, Entrada } from "@/components/ui/campo";
import { Dialogo } from "@/components/ui/dialogo";
import { ListaPestanas, PanelPestana, Pestana, Pestanas } from "@/components/ui/pestanas";
import { Tarjeta } from "@/components/ui/tarjeta";
import { cn } from "@/utils/cn";
import { fecha } from "@/utils/formato";
import { consultas, erroresDe, mensajeError, P, useAccion, type LineaPlan, type Proyeccion, type Semestre, type Simulacion, type Supuesto, type Tarifa } from "../api";
import { $, BotonAccion, Consulta, Datos, EncabezadoPagina, Estado, n, SelectorPeriodo, Tabla, usePeriodo } from "../components/base";
import { usePestana } from "../components/pestana";

export function Planeacion() {
  const sel = usePeriodo();
  const p = sel.periodo ?? "";
  const semestre = useQuery({ ...consultas.semestre(p), enabled: !!p });
  const [pestana, setPestana] = usePestana("resumen");
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Planeación" descripcion="Cuota, tarifas, plan de transporte y fondos del semestre, con su proyección y simulación." acciones={<SelectorPeriodo {...sel} />} />
      <Consulta consulta={p ? semestre : { ...semestre, isPending: true }}>
        {(s) => (
          <Pestanas value={pestana} onValueChange={setPestana}>
            <ListaPestanas className="overflow-x-auto">
              <Pestana value="resumen">Resumen</Pestana>
              <Pestana value="simulacion">Simulación</Pestana>
              <Pestana value="cuota">Cuota</Pestana>
              <Pestana value="transporte">Tarifas y plan</Pestana>
              <Pestana value="revisiones">Aprobación y revisiones</Pestana>
            </ListaPestanas>
            <PanelPestana value="resumen"><Resumen s={s} /></PanelPestana>
            <PanelPestana value="simulacion"><Simulador s={s} /></PanelPestana>
            <PanelPestana value="cuota"><Cuota s={s} /></PanelPestana>
            <PanelPestana value="transporte"><Transporte s={s} /></PanelPestana>
            <PanelPestana value="revisiones"><Revisiones s={s} /></PanelPestana>
          </Pestanas>
        )}
      </Consulta>
    </div>
  );
}

const motivoSi = (s: Semestre) => ({ nombre: "motivo", etiqueta: "Motivo", tipo: "area" as const, requerido: s.estado === "APROBADO", ayuda: s.estado === "APROBADO" ? "Con el presupuesto aprobado, el cambio es una revisión extraordinaria." : undefined });

function Resumen({ s }: { s: Semestre }) {
  const proyeccion = useQuery(consultas.tablero(s.periodo));
  const supuestos = useQuery({ ...consultas.supuestos(s.periodo), enabled: s.es_demo });
  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <Tarjeta className="p-5">
        <h2 className="mb-3 text-lg font-semibold">Semestre {s.periodo}</h2>
        <Datos filas={[
          ["Planeación", <Estado key="e" valor={s.estado} />],
          ["Cierre financiero", <Estado key="f" valor={s.estado_financiero} />],
          ["Periodo en Voluntariado", s.estado_periodo.toLowerCase()],
          ["Cuota ordinaria", $(s.cuota_total)],
          ["Parcialidades", s.parcialidades.length],
          ["Cupo mínimo por salida", s.cupo_minimo],
          ["Capacidad habitual", s.capacidad_habitual],
          ["Apertura de caja", s.apertura_caja ? $(s.apertura_caja.saldo_general_inicial) : "Por confirmar"],
        ]} />
        <div className="mt-4">
          <BotonAccion texto="Cambiar cupo y capacidad" titulo="Cupo mínimo y capacidad" textoBoton="Guardar" disabled={s.estado_financiero === "CERRADO"}
            campos={[
              { nombre: "cupo_minimo", etiqueta: "Cupo mínimo", tipo: "entero", requerido: true, min: 1, inicial: String(s.cupo_minimo) },
              { nombre: "capacidad_habitual", etiqueta: "Capacidad habitual", tipo: "entero", requerido: true, min: 1, inicial: String(s.capacidad_habitual) },
            ]}
            accion={(v) => ({ ruta: `${P}/semestres/${s.periodo}`, metodo: "PATCH", cuerpo: { version: s.version, cupo_minimo: Number(v.cupo_minimo), capacidad_habitual: Number(v.capacidad_habitual) } })} />
        </div>
      </Tarjeta>
      <Tarjeta className="p-5 lg:col-span-2">
        <h2 className="mb-3 text-lg font-semibold">Proyección vigente</h2>
        <Consulta consulta={proyeccion}>{(t) => <CuadroProyeccion p={t.proyeccion} />}</Consulta>
        {s.es_demo && supuestos.data && supuestos.data.length > 0 && (
          <div className="mt-5 border-t border-borde/60 pt-4">
            <h3 className="mb-2 text-sm font-semibold">Supuestos de la demo</h3>
            {supuestos.data.map((x) => <FilaSupuesto key={x.codigo} x={x} periodo={s.periodo} />)}
          </div>
        )}
      </Tarjeta>
      <Tarjeta className="overflow-hidden lg:col-span-3">
        <h2 className="px-5 pt-5 text-lg font-semibold">Gastos operativos</h2>
        <Tabla titulo="Gastos operativos" clave={(g) => g.codigo} filas={s.gastos_operativos} vacio="Sin gastos operativos"
          columnas={[
            { titulo: "Concepto", celda: (g) => <>{g.concepto}{!g.activo && <span className="ml-2 text-xs text-tenue">(inactivo)</span>}</> },
            { titulo: "Periodicidad", celda: (g) => g.periodicidad.toLowerCase() },
            { titulo: "Costo unitario", derecha: true, celda: (g) => $(g.costo_unitario) },
            { titulo: "Cantidad", derecha: true, celda: (g) => Number(g.cantidad_semestre) },
            { titulo: "Del semestre", derecha: true, celda: (g) => $(n(g.costo_unitario) * n(g.cantidad_semestre)) },
          ]} />
      </Tarjeta>
    </div>
  );
}

function FilaSupuesto({ x, periodo }: { x: Supuesto; periodo: string }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <div>
        <p className="font-medium">{x.nombre} {!x.activo && <span className="text-xs text-tenue">(desactivado)</span>}</p>
        <p className="text-xs text-aviso">Supuesto de simulación: no es dinero recibido ni comprometido.</p>
      </div>
      <div className="flex items-center gap-2">
        <strong className="tabular-nums">{$(x.monto)}</strong>
        <BotonAccion texto="Cambiar" titulo={x.nombre} textoBoton="Guardar"
          campos={[{ nombre: "monto", etiqueta: "Monto estimado", tipo: "dinero", requerido: true, inicial: x.monto }, { nombre: "activo", etiqueta: "Incluirlo en la proyección", tipo: "casilla", inicial: x.activo }]}
          accion={(v) => ({ ruta: `${P}/semestres/${periodo}/supuestos/${x.codigo}`, metodo: "PATCH", cuerpo: { version: x.version, monto: v.monto, activo: String(v.activo) === "true" } })} />
      </div>
    </div>
  );
}

/** Ingresos, egresos y resultado de una proyección. */
function CuadroProyeccion({ p, comparar }: { p: Proyeccion; comparar?: Proyeccion }) {
  const fila = (k: string, a: string, b?: string, fuerte?: boolean): [string, ReactNode] => [k, (
    <span key={k} className={cn(fuerte && "font-semibold")}>
      {$(a)}
      {b !== undefined && n(b) !== n(a) && <span className={cn("ml-2 text-xs", n(a) - n(b) > 0 ? "text-exito" : "text-error")}>{n(a) - n(b) > 0 ? "+" : "−"}{$(Math.abs(n(a) - n(b)))}</span>}
    </span>
  )];
  const c = comparar;
  return (
    <div className="grid gap-6 sm:grid-cols-2">
      <div>
        <h3 className="mb-2 text-sm font-semibold text-olivo">Ingresos proyectados</h3>
        <Datos filas={[
          fila(p.ingresos_proyectados.cuotas.fuente === "CUOTAS_ASIGNADAS" ? "Cuotas asignadas" : `Cuotas (${p.ingresos_proyectados.cuotas.integrantes_activos} activos × cuota)`, p.ingresos_proyectados.cuotas.proyectado, c?.ingresos_proyectados.cuotas.proyectado),
          fila("Rifas", p.ingresos_proyectados.rifas.proyectado, c?.ingresos_proyectados.rifas.proyectado),
          ...(n(p.ingresos_proyectados.total_supuestos) > 0 || (c && n(c.ingresos_proyectados.total_supuestos) > 0) ? [fila("Supuestos (simulación)", p.ingresos_proyectados.total_supuestos, c?.ingresos_proyectados.total_supuestos)] : []),
          fila("Total", p.ingresos_proyectados.total, c?.ingresos_proyectados.total, true),
        ]} />
      </div>
      <div>
        <h3 className="mb-2 text-sm font-semibold text-olivo">Egresos proyectados</h3>
        <Datos filas={[
          fila("Transporte", p.egresos_proyectados.transporte.proyectado, c?.egresos_proyectados.transporte.proyectado),
          fila("Gastos operativos", p.egresos_proyectados.gastos_operativos, c?.egresos_proyectados.gastos_operativos),
          fila("Fondos", p.egresos_proyectados.fondos, c?.egresos_proyectados.fondos),
          ...(n(p.egresos_proyectados.asignaciones_adicionales_fondos) > 0 ? [fila("Asignaciones adicionales", p.egresos_proyectados.asignaciones_adicionales_fondos, c?.egresos_proyectados.asignaciones_adicionales_fondos)] : []),
          fila("Total", p.egresos_proyectados.total, c?.egresos_proyectados.total, true),
        ]} />
      </div>
      <div className="flex items-center justify-between rounded-lg bg-destacado px-4 py-3 sm:col-span-2">
        <span className="text-sm font-medium">Resultado proyectado</span>
        <span className={cn("font-titulo text-xl font-semibold", n(p.resultado_proyectado) < 0 ? "text-error" : "text-bosque")}>
          {$(p.resultado_proyectado)}
          {c && n(c.resultado_proyectado) !== n(p.resultado_proyectado) && (
            <span className={cn("ml-2 text-sm", n(p.resultado_proyectado) > n(c.resultado_proyectado) ? "text-exito" : "text-error")}>
              ({n(p.resultado_proyectado) > n(c.resultado_proyectado) ? "+" : "−"}{$(Math.abs(n(p.resultado_proyectado) - n(c.resultado_proyectado)))})
            </span>
          )}
        </span>
      </div>
      {p.advertencias.map((a) => <Aviso key={a} tono="aviso" className="sm:col-span-2">{a}</Aviso>)}
    </div>
  );
}

function Simulador({ s }: { s: Semestre }) {
  const plan = useQuery(consultas.plan(s.periodo));
  const tarifas = useQuery(consultas.tarifas(s.periodo));
  const supuestos = useQuery({ ...consultas.supuestos(s.periodo), enabled: s.es_demo });
  const [cuota, setCuota] = useState("");
  const [cantidades, setCantidades] = useState<Record<string, string>>({});
  const [montos, setMontos] = useState<Record<string, string>>({});
  const [fondos, setFondos] = useState<Record<number, string>>({});
  const [recursos, setRecursos] = useState<Record<string, string>>({});
  const simular = useMutation({
    mutationFn: (cuerpo: unknown) => api<Simulacion>(`${P}/semestres/${s.periodo}/simulacion`, { metodo: "POST", cuerpo }),
  });
  const clave = (x: { comunidad_id: number; tipo_brigada: string; plazas: number }) => `${x.comunidad_id}-${x.tipo_brigada}-${x.plazas}`;
  const cambios = () => ({
    cuota: cuota.trim() || undefined,
    plan: (plan.data ?? []).filter((l) => cantidades[clave(l)] !== undefined && cantidades[clave(l)] !== String(l.cantidad) && l.version !== null)
      .map((l) => ({ comunidad_id: l.comunidad_id, tipo_brigada: l.tipo_brigada, plazas: l.plazas, cantidad: Number(cantidades[clave(l)]) })),
    tarifas: (tarifas.data ?? []).filter((t) => montos[clave(t)] && n(montos[clave(t)]) !== n(t.monto))
      .map((t) => ({ comunidad_id: t.comunidad_id, tipo_brigada: t.tipo_brigada, plazas: t.plazas, monto: montos[clave(t)] })),
    fondos: s.fondos.filter((f) => fondos[f.fondo_periodo_id] && n(fondos[f.fondo_periodo_id]) !== n(f.asignacion_nueva))
      .map((f) => ({ fondo_periodo_id: f.fondo_periodo_id, asignacion_nueva: fondos[f.fondo_periodo_id] })),
    supuestos: (supuestos.data ?? []).filter((x) => recursos[x.codigo] && n(recursos[x.codigo]) !== n(x.monto)).map((x) => ({ codigo: x.codigo, monto: recursos[x.codigo] })),
  });
  // Cada cambio vuelve a simular (con una pausa breve mientras se escribe).
  const firma = JSON.stringify(cambios());
  useEffect(() => {
    const t = setTimeout(() => simular.mutate(JSON.parse(firma)), 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [firma]);
  const reiniciar = () => { setCuota(""); setCantidades({}); setMontos({}); setFondos({}); setRecursos({}); };
  const r = simular.data;
  return (
    <div className="grid gap-6 lg:grid-cols-5">
      <Tarjeta className="space-y-5 p-5 lg:col-span-2">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-lg font-semibold"><FlaskConical className="size-5 text-olivo" aria-hidden />Supuestos</h2>
          <Boton tamano="sm" variante="fantasma" onClick={reiniciar}><RotateCcw className="size-4" aria-hidden />Restablecer</Boton>
        </div>
        <p className="text-sm text-tenue">Cambia cualquier cifra y la proyección se recalcula. Nada se guarda.</p>
        <Campo id="s-cuota" etiqueta="Cuota por integrante" ayuda={`Vigente: ${$(s.cuota_total)}`}>
          <Entrada id="s-cuota" inputMode="decimal" placeholder={s.cuota_total} value={cuota} onChange={(e) => setCuota(e.target.value)} />
        </Campo>
        {(supuestos.data ?? []).map((x) => (
          <Campo key={x.codigo} id={`s-${x.codigo}`} etiqueta={`${x.nombre} (supuesto)`} ayuda={`Vigente: ${$(x.monto)}`}>
            <Entrada id={`s-${x.codigo}`} inputMode="decimal" placeholder={x.monto} value={recursos[x.codigo] ?? ""} onChange={(e) => setRecursos((v) => ({ ...v, [x.codigo]: e.target.value }))} />
          </Campo>
        ))}
        <div>
          <h3 className="mb-2 text-sm font-semibold">Brigadas planeadas y tarifas</h3>
          <div className="space-y-2">
            {(plan.data ?? []).filter((l) => l.version !== null).map((l) => {
              const t = tarifas.data?.find((x) => clave(x) === clave(l));
              return (
                <div key={clave(l)} className="grid grid-cols-[1fr_4.5rem_7rem] items-center gap-2 text-sm">
                  <span className="truncate">{l.comunidad} · {l.tipo_brigada === "SIMPLE" ? "simple" : "doble"}</span>
                  <Entrada aria-label={`Brigadas ${l.comunidad} ${l.tipo_brigada}`} type="number" min={0} max={30} value={cantidades[clave(l)] ?? String(l.cantidad)}
                    onChange={(e) => setCantidades((v) => ({ ...v, [clave(l)]: e.target.value }))} />
                  <Entrada aria-label={`Tarifa ${l.comunidad} ${l.tipo_brigada}`} inputMode="decimal" placeholder={t?.monto ?? "—"} disabled={!t} value={montos[clave(l)] ?? ""}
                    onChange={(e) => setMontos((v) => ({ ...v, [clave(l)]: e.target.value }))} />
                </div>
              );
            })}
          </div>
        </div>
        <details>
          <summary className="cursor-pointer text-sm font-semibold">Asignación de fondos</summary>
          <div className="mt-2 space-y-2">
            {s.fondos.map((f) => (
              <div key={f.fondo_periodo_id} className="grid grid-cols-[1fr_7rem] items-center gap-2 text-sm">
                <span className="truncate">{f.comunidad} · {f.microproyecto ?? "General"}</span>
                <Entrada aria-label={`Fondo ${f.comunidad} ${f.microproyecto ?? "General"}`} inputMode="decimal" placeholder={f.asignacion_nueva} value={fondos[f.fondo_periodo_id] ?? ""}
                  onChange={(e) => setFondos((v) => ({ ...v, [f.fondo_periodo_id]: e.target.value }))} />
              </div>
            ))}
          </div>
        </details>
      </Tarjeta>
      <Tarjeta className="p-5 lg:col-span-3">
        <h2 className="mb-1 text-lg font-semibold">Resultado de la simulación</h2>
        <p className="mb-4 text-sm text-tenue">Comparado con la proyección vigente.</p>
        {simular.isError ? <Aviso tono="error" titulo={mensajeError(simular.error)}>Revisa los valores: usa importes con hasta dos decimales.</Aviso>
          : !r ? <p className="py-8 text-center text-sm text-tenue">Calculando…</p>
          : <div className={cn(simular.isPending && "opacity-60")}><CuadroProyeccion p={r.simulada} comparar={r.actual} /></div>}
      </Tarjeta>
    </div>
  );
}

function Cuota({ s }: { s: Semestre }) {
  const [abierto, setAbierto] = useState(false);
  return (
    <Tarjeta className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 pt-5">
        <div>
          <h2 className="text-lg font-semibold">Cuota ordinaria: {$(s.cuota_total)}</h2>
          <p className="text-sm text-tenue">Las obligaciones ya generadas no cambian al modificar la cuota; cada diferencia se corrige con un ajuste.</p>
        </div>
        <Boton variante="secundario" onClick={() => setAbierto(true)} disabled={s.estado_financiero === "CERRADO"}>Cambiar cuota</Boton>
        <DialogoCuota s={s} abierto={abierto} alCambiar={setAbierto} />
      </div>
      <Tabla titulo="Parcialidades vigentes" clave={(x) => x.numero} filas={s.parcialidades} vacio="Sin parcialidades"
        columnas={[
          { titulo: "Parcialidad", celda: (x) => x.numero },
          { titulo: "Fecha límite", celda: (x) => fecha(x.fecha_limite) },
          { titulo: "Monto", derecha: true, celda: (x) => $(x.monto) },
        ]} />
    </Tarjeta>
  );
}

function DialogoCuota({ s, abierto, alCambiar }: { s: Semestre; abierto: boolean; alCambiar: (a: boolean) => void }) {
  const envio = useAccion();
  const [filas, setFilas] = useState<{ fecha_limite: string; monto: string }[]>([]);
  const [motivo, setMotivo] = useState("");
  useEffect(() => {
    if (abierto) { setFilas(s.parcialidades.map((x) => ({ fecha_limite: x.fecha_limite, monto: x.monto }))); setMotivo(""); envio.reset(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [abierto]);
  const total = filas.reduce((t, f) => t + n(f.monto), 0);
  const errores = erroresDe(envio.error);
  const cambiar = (i: number, k: "fecha_limite" | "monto", v: string) => setFilas((xs) => xs.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  return (
    <Dialogo abierto={abierto} alCambiar={alCambiar} titulo="Cuota y parcialidades" descripcion="La cuota es la suma de las parcialidades, de 1 a 12, en orden de fecha." className="w-[min(92vw,36rem)]">
      <form className="flex flex-col gap-4" onSubmit={(e) => {
        e.preventDefault();
        envio.mutateAsync({ ruta: `${P}/semestres/${s.periodo}/cuota`, metodo: "PUT", cuerpo: { version: s.version, cuota_total: total.toFixed(2), parcialidades: filas, motivo: motivo.trim() || null } })
          .then(() => alCambiar(false)).catch(() => {});
      }}>
        {envio.isError && <Aviso tono="error" titulo={mensajeError(envio.error)}>{errores.length > 0 && <ul className="list-disc pl-4">{errores.map((x) => <li key={x}>{x}</li>)}</ul>}</Aviso>}
        <div className="space-y-2">
          {filas.map((f, i) => (
            <div key={i} className="grid grid-cols-[2rem_1fr_8rem_2rem] items-center gap-2 text-sm">
              <span className="text-tenue">{i + 1}</span>
              <Entrada type="date" aria-label={`Fecha de la parcialidad ${i + 1}`} value={f.fecha_limite} onChange={(e) => cambiar(i, "fecha_limite", e.target.value)} />
              <Entrada inputMode="decimal" aria-label={`Monto de la parcialidad ${i + 1}`} value={f.monto} onChange={(e) => cambiar(i, "monto", e.target.value)} />
              <button type="button" className="cursor-pointer rounded p-1 text-tenue hover:bg-error-fondo hover:text-error disabled:opacity-40" aria-label={`Quitar la parcialidad ${i + 1}`}
                disabled={filas.length === 1} onClick={() => setFilas((xs) => xs.filter((_, j) => j !== i))}><Trash2 className="size-4" /></button>
            </div>
          ))}
        </div>
        <Boton variante="fantasma" tamano="sm" className="self-start" disabled={filas.length >= 12} onClick={() => setFilas((xs) => [...xs, { fecha_limite: "", monto: "" }])}>
          <Plus className="size-4" aria-hidden />Agregar parcialidad
        </Boton>
        <p className="rounded-lg bg-destacado px-3 py-2 text-sm">Cuota total: <strong className="tabular-nums">{$(total)}</strong> (vigente {$(s.cuota_total)})</p>
        <Campo id="c-motivo" etiqueta={`Motivo${s.estado === "APROBADO" ? "" : " (obligatorio si ya hay cuotas asignadas)"}`}>
          <Entrada id="c-motivo" maxLength={500} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
        </Campo>
        <div className="flex justify-end gap-2">
          <Boton variante="secundario" onClick={() => alCambiar(false)} disabled={envio.isPending}>Cancelar</Boton>
          <Boton type="submit" cargando={envio.isPending} disabled={filas.some((f) => !f.fecha_limite || !(n(f.monto) > 0))}>Guardar</Boton>
        </div>
      </form>
    </Dialogo>
  );
}

function Transporte({ s }: { s: Semestre }) {
  const tarifas = useQuery(consultas.tarifas(s.periodo));
  const plan = useQuery(consultas.plan(s.periodo));
  const cerrado = s.estado_financiero === "CERRADO";
  return (
    <div className="space-y-6">
      <Tarjeta className="overflow-hidden">
        <h2 className="px-5 pt-5 text-lg font-semibold">Tarifas de transporte</h2>
        <p className="px-5 text-sm text-tenue">Una tarifa nueva se aplica a las salidas programadas sin precio confirmado; las realizadas nunca cambian.</p>
        <Consulta consulta={tarifas} vacio={(d) => d.length === 0 && "Sin tarifas"}>
          {(d) => (
            <Tabla titulo="Tarifas vigentes" clave={(t) => t.id} filas={d}
              columnas={[
                { titulo: "Comunidad", celda: (t) => t.comunidad },
                { titulo: "Tipo", celda: (t) => `${t.tipo_brigada === "SIMPLE" ? "Simple" : "Doble"} · ${t.plazas} plazas` },
                { titulo: "Monto", derecha: true, celda: (t) => <>{$(t.monto)}<span className="block text-xs text-tenue">{t.incluye_iva ? "con IVA" : "sin IVA"}</span></> },
                { titulo: "", celda: (t: Tarifa) => !cerrado && (
                  <BotonAccion texto="Cambiar" titulo={`Tarifa ${t.comunidad} · ${t.tipo_brigada.toLowerCase()}`} textoBoton="Guardar"
                    campos={[
                      { nombre: "monto", etiqueta: "Monto", tipo: "dinero", requerido: true, inicial: t.monto },
                      { nombre: "incluye_iva", etiqueta: "Incluye IVA", tipo: "casilla", inicial: t.incluye_iva },
                      motivoSi(s),
                    ]}
                    accion={(v) => ({ ruta: `${P}/semestres/${s.periodo}/tarifas/${t.comunidad_id}/${t.tipo_brigada}/${t.plazas}`, metodo: "PUT", cuerpo: { version: t.version, monto: v.monto, incluye_iva: String(v.incluye_iva) === "true", motivo: v.motivo || null } })} />
                ) },
              ]} />
          )}
        </Consulta>
      </Tarjeta>
      <Tarjeta className="overflow-hidden">
        <h2 className="px-5 pt-5 text-lg font-semibold">Plan de transporte</h2>
        <Consulta consulta={plan} vacio={(d) => d.length === 0 && "Sin plan"}>
          {(d) => (
            <Tabla titulo="Plan de transporte" clave={(l) => `${l.comunidad_id}-${l.tipo_brigada}-${l.plazas}`} filas={d}
              columnas={[
                { titulo: "Comunidad", celda: (l) => l.comunidad },
                { titulo: "Tipo", celda: (l) => `${l.tipo_brigada === "SIMPLE" ? "Simple" : "Doble"} · ${l.plazas} plazas` },
                { titulo: "Planeadas", derecha: true, celda: (l) => l.cantidad },
                { titulo: "Avance", derecha: true, celda: (l) => `${l.realizadas} realizadas · ${l.programadas} programadas` },
                { titulo: "Costo proyectado", derecha: true, celda: (l) => $(l.costo_proyectado) },
                { titulo: "", celda: (l: LineaPlan) => !cerrado && (
                  <BotonAccion texto="Cambiar" titulo={`Plan ${l.comunidad} · ${l.tipo_brigada.toLowerCase()}`} textoBoton="Guardar"
                    campos={[{ nombre: "cantidad", etiqueta: "Brigadas planeadas", tipo: "entero", requerido: true, min: 0, max: 30, inicial: String(l.cantidad) }, motivoSi(s)]}
                    accion={(v) => ({ ruta: `${P}/semestres/${s.periodo}/plan/${l.comunidad_id}/${l.tipo_brigada}/${l.plazas}`, metodo: "PUT", cuerpo: { version: l.version, cantidad: Number(v.cantidad), motivo: v.motivo || null } })} />
                ) },
              ]} />
          )}
        </Consulta>
      </Tarjeta>
    </div>
  );
}

function Revisiones({ s }: { s: Semestre }) {
  const revisiones = useQuery(consultas.revisiones(s.periodo));
  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <Tarjeta className="space-y-4 p-5">
        <h2 className="text-lg font-semibold">Estado</h2>
        <p className="text-sm">Planeación <Estado valor={s.estado} /> · cierre <Estado valor={s.estado_financiero} /></p>
        {s.estado === "BORRADOR" && (
          <BotonAccion variante="primario" tamano="md" texto="Aprobar planeación" titulo="Aprobar la planeación" textoBoton="Aprobar" campos={[]}
            descripcion="Se guarda la línea base. Desde entonces cada cambio de cuota, tarifa o plan pide motivo y deja una revisión."
            confirmacion="Revisé la cuota, las tarifas, el plan y los fondos."
            accion={() => ({ ruta: `${P}/semestres/${s.periodo}/aprobacion`, cuerpo: { version: s.version } })} />
        )}
        {s.estado === "APROBADO" && s.estado_financiero === "ABIERTO" && (
          <>
            <BotonAccion texto="Nueva línea base" titulo="Revisión extraordinaria" textoBoton="Guardar revisión"
              descripcion="Fija la proyección actual como línea base, por ejemplo después de reprogramar brigadas."
              campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
              accion={(v) => ({ ruta: `${P}/semestres/${s.periodo}/revisiones`, cuerpo: { version: s.version, motivo: v.motivo } })} />
            <BotonAccion texto="Cierre financiero" variante="peligro" titulo="Cierre financiero" textoBoton="Cerrar el semestre" peligro
              descripcion="No se puede cerrar con comprobantes, reembolsos o salidas pendientes. Los adeudos siguen cobrándose."
              confirmacion="Entiendo que después del cierre ya no se registran movimientos del semestre."
              campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
              accion={(v) => ({ ruta: `${P}/semestres/${s.periodo}/cierre-financiero`, cuerpo: { version: s.version, motivo: v.motivo } })} />
          </>
        )}
      </Tarjeta>
      <Tarjeta className="overflow-hidden lg:col-span-2">
        <h2 className="px-5 pt-5 text-lg font-semibold">Revisiones</h2>
        <Consulta consulta={revisiones} vacio={(d) => d.length === 0 && "Sin revisiones: la planeación no se ha aprobado"}>
          {(d) => (
            <Tabla titulo="Revisiones del presupuesto" clave={(r) => r.numero} filas={[...d].reverse()}
              columnas={[
                { titulo: "#", celda: (r) => r.numero },
                { titulo: "Tipo", celda: (r) => (r.tipo === "APROBACION" ? "Aprobación" : r.tipo === "CIERRE" ? "Cierre" : "Revisión") },
                { titulo: "Fecha", celda: (r) => fecha(r.creado_en) },
                { titulo: "Motivo", celda: (r) => r.motivo ?? "—" },
              ]} />
          )}
        </Consulta>
      </Tarjeta>
    </div>
  );
}
