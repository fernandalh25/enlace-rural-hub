import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Aviso } from "@/components/ui/aviso";
import { Entrada } from "@/components/ui/campo";
import { Tarjeta } from "@/components/ui/tarjeta";
import { cn } from "@/utils/cn";
import { fecha } from "@/utils/formato";
import { consultas, P, type MovimientoCaja } from "../api";
import { $, BarraFiltros, BotonAccion, Consulta, EncabezadoPagina, Filtro, Kpi, n, SelectorPeriodo, Tabla, usePeriodo, VerArchivo } from "../components/base";

const ORIGEN = (m: MovimientoCaja) =>
  m.pago_id ? "Pago de cuota" : m.ingreso_id ? "Ingreso" : m.gasto_id ? "Gasto" : m.tipo === "ENTREGA" ? "Entrega a responsable" : "Devolución de responsable";

export function Caja() {
  const sel = usePeriodo();
  const [filtros, setFiltros] = useState<{ desde?: string; hasta?: string; tipo?: string; cuenta?: string }>({});
  const consulta = useQuery({ ...consultas.caja(sel.periodo ?? "", filtros), enabled: !!sel.periodo });
  const cambiar = (k: keyof typeof filtros, v: string) => setFiltros((f) => ({ ...f, [k]: v || undefined }));
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Libro de caja" descripcion="Cada entrada y salida de dinero del semestre, en la caja central y en custodia de responsables."
        acciones={<SelectorPeriodo {...sel} />} />
      <Consulta consulta={sel.periodo ? consulta : { ...consulta, isPending: true }}>
        {(d) => (
          <>
            {!d.apertura ? (
              <Aviso tono="aviso" titulo="Saldo inicial por confirmar">
                <p>Sin la apertura, el saldo de la caja central solo muestra los movimientos netos; nunca se supone cero.</p>
                <div className="mt-2">
                  <BotonAccion texto="Confirmar apertura" titulo="Apertura de caja" textoBoton="Confirmar"
                    descripcion="El efectivo y el saldo en banco al empezar el semestre, de un arqueo o estado de cuenta. Se confirma una sola vez."
                    confirmacion="Confirmo que la cifra sale de un arqueo o de un estado de cuenta."
                    campos={[
                      { nombre: "saldo_general_inicial", etiqueta: "Saldo inicial total", tipo: "dinero", requerido: true },
                      { nombre: "desglose", etiqueta: "Indicar cuánto estaba en custodia", tipo: "casilla" },
                      { nombre: "saldo_central", etiqueta: "En la caja central", tipo: "dinero", requerido: true, visible: (v) => String(v.desglose) === "true" },
                      { nombre: "saldo_custodia", etiqueta: "En custodia de responsables", tipo: "dinero", requerido: true, visible: (v) => String(v.desglose) === "true" },
                      { nombre: "referencia", etiqueta: "De dónde sale la cifra", tipo: "texto", requerido: true, ayuda: "Por ejemplo: arqueo del 10 de agosto." },
                    ]}
                    accion={(v) => ({ ruta: `${P}/semestres/${d.periodo}/apertura-caja`, cuerpo: {
                      saldo_general_inicial: v.saldo_general_inicial, referencia: v.referencia,
                      saldo_central: String(v.desglose) === "true" ? v.saldo_central : null,
                      saldo_custodia: String(v.desglose) === "true" ? v.saldo_custodia : null } })} />
                </div>
              </Aviso>
            ) : null}
            <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Saldos">
              <Kpi etiqueta="Caja central" valor={d.totales.central != null ? $(d.totales.central) : "Por confirmar"}
                detalle={d.apertura ? `Apertura ${$(d.apertura.saldo_central ?? d.apertura.saldo_general_inicial)} · ${d.apertura.referencia}` : `Neto del semestre ${$(d.totales.neto_central)}`} />
              <Kpi etiqueta="Entradas" valor={$(d.totales.entradas)} detalle={d.filtrado ? "Con los filtros aplicados" : "Del semestre"} />
              <Kpi etiqueta="Salidas" valor={$(d.totales.salidas)} detalle={d.filtrado ? "Con los filtros aplicados" : "Del semestre"} />
              <Kpi etiqueta="En custodia" valor={$(d.totales.custodias.reduce((s, c) => s + n(c.efectivo), 0))}
                detalle={d.totales.custodias.length ? d.totales.custodias.map((c) => `${c.nombre}: ${$(c.efectivo)}`).join(" · ") : "Nadie tiene efectivo"} />
            </section>
            <Tarjeta className="overflow-hidden">
              <BarraFiltros>
                <label className="flex flex-col gap-1"><span className="text-xs font-medium text-tenue">Desde</span><Entrada type="date" value={filtros.desde ?? ""} onChange={(e) => cambiar("desde", e.target.value)} /></label>
                <label className="flex flex-col gap-1"><span className="text-xs font-medium text-tenue">Hasta</span><Entrada type="date" value={filtros.hasta ?? ""} onChange={(e) => cambiar("hasta", e.target.value)} /></label>
                <Filtro etiqueta="Tipo" valor={filtros.tipo ?? ""} alCambiar={(v) => cambiar("tipo", v)}>
                  <option value="">Todos</option>
                  <option value="INGRESO">Ingresos</option>
                  <option value="EGRESO">Egresos</option>
                  <option value="ENTREGA">Entregas</option>
                  <option value="DEVOLUCION">Devoluciones</option>
                </Filtro>
                <Filtro etiqueta="Cuenta" valor={filtros.cuenta ?? ""} alCambiar={(v) => cambiar("cuenta", v)}>
                  <option value="">Todas</option>
                  <option value="CENTRAL">Caja central</option>
                  <option value="CUSTODIA">Custodia</option>
                </Filtro>
                <span className="ml-auto self-center text-xs text-tenue">{d.movimientos.length} movimientos</span>
              </BarraFiltros>
              <Tabla titulo="Movimientos de caja" clave={(m) => m.id} filas={[...d.movimientos].reverse()} vacio="Sin movimientos con estos filtros" atenuada={consulta.isFetching}
                columnas={[
                  { titulo: "Fecha", celda: (m) => fecha(m.fecha) },
                  { titulo: "Concepto", celda: (m) => <>{m.revierte_id ? "Reverso: " : ""}{ORIGEN(m)}<span className="block text-xs text-tenue">{[m.nota, m.referencia, m.custodio].filter(Boolean).join(" · ")}</span></> },
                  { titulo: "Cuenta", celda: (m) => (m.cuenta === "CENTRAL" && !["ENTREGA", "DEVOLUCION"].includes(m.tipo) ? "Central" : m.tipo === "ENTREGA" || m.tipo === "DEVOLUCION" ? "Central ↔ custodia" : "Custodia") },
                  { titulo: "Central", derecha: true, celda: (m) => <Efecto v={m.efecto_central} /> },
                  { titulo: "Custodia", derecha: true, celda: (m) => <Efecto v={m.efecto_custodia} /> },
                  { titulo: "", celda: (m) => (m.comprobante_id ? <VerArchivo id={m.comprobante_id} texto="Ver" /> : m.revertido ? <span className="text-xs text-tenue">Revertido</span> : null) },
                ]} />
            </Tarjeta>
          </>
        )}
      </Consulta>
    </div>
  );
}

function Efecto({ v }: { v: string }) {
  const x = n(v);
  if (x === 0) return <span className="text-tenue">—</span>;
  return <span className={cn(x > 0 ? "text-exito" : "text-texto")}>{x > 0 ? "+" : "−"}{$(Math.abs(x))}</span>;
}
