import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Aviso } from "@/components/ui/aviso";
import { Tarjeta } from "@/components/ui/tarjeta";
import { pct } from "@/utils/formato";
import { consultas, type Tablero as DatosTablero } from "../api";
import { $, Consulta, EncabezadoPagina, Estado, Kpi, Medidor, n, SelectorPeriodo, usePeriodo } from "../components/base";
import { Barras, GraficaCobranza, GraficaFlujo } from "../components/graficas";

export function Tablero() {
  const sel = usePeriodo();
  const consulta = useQuery({ ...consultas.tablero(sel.periodo ?? ""), enabled: !!sel.periodo });
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Presupuesto" descripcion="Cómo va el semestre: cobranza, caja, fondos y pendientes." acciones={<SelectorPeriodo {...sel} />} />
      {!sel.periodo && !sel.cargando ? (
        <Aviso tono="info" titulo="Sin semestres con presupuesto">Carga la configuración del semestre para empezar.</Aviso>
      ) : (
        <Consulta consulta={sel.periodo ? consulta : { ...consulta, isPending: true }}>{(t) => <Contenido t={t} />}</Consulta>
      )}
    </div>
  );
}

function Contenido({ t }: { t: DatosTablero }) {
  const p = t.proyeccion;
  const c = t.cuotas;
  const egresos = p.egresos_proyectados;
  const sinCaja = p.caja.estado === "POR_CONFIRMAR";
  const q = `?periodo=${t.periodo}`;
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 text-sm text-tenue">
        Planeación <Estado valor={p.estado} /> · Cierre financiero <Estado valor={p.estado_financiero} />
      </div>
      {p.advertencias.map((a) => <Aviso key={a} tono="aviso">{a}</Aviso>)}

      <section aria-label="Indicadores" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi etiqueta="Resultado proyectado" valor={$(p.resultado_proyectado)} tono={n(p.resultado_proyectado) < 0 ? "error" : undefined}
          detalle={`Ingresos ${$(p.ingresos_proyectados.total)} · egresos ${$(egresos.total)}`} />
        <Kpi etiqueta="Cobrado de cuotas" valor={c.porcentaje_cobrado ? pct(n(c.porcentaje_cobrado)) : "—"}
          detalle={`${$(c.totales.pagado)} de ${$(n(c.totales.cuotas) + n(c.totales.ajustes))}`} />
        <Kpi etiqueta="Vencido sin pagar" valor={$(c.totales.vencido)} tono={n(c.totales.vencido) > 0 ? "aviso" : undefined}
          detalle={`Pendiente total ${$(c.totales.pendiente)}`} />
        <Kpi etiqueta="Caja disponible" valor={sinCaja ? "Por confirmar" : $(p.caja.disponible)}
          detalle={sinCaja ? `Movimientos netos ${$(p.caja.movimientos_netos)}; falta la apertura` : `Comprometido ${$(p.comprometido)}`} />
      </section>

      <div className="grid gap-6 lg:grid-cols-5">
        <Tarjeta className="p-5 lg:col-span-3">
          <Titulo enlace={`/presupuesto/cobranza${q}`} texto="Ver cobranza">Cobranza por vencimiento</Titulo>
          {c.por_vencimiento.length ? <GraficaCobranza datos={c.por_vencimiento} /> : <p className="py-8 text-center text-sm text-tenue">Todavía no hay cuotas asignadas.</p>}
          <p className="mt-3 text-xs text-tenue">
            {c.personas} personas con cuota{c.sin_cuota > 0 && ` · ${c.sin_cuota} inscritas sin cuota`} ·{" "}
            {Object.entries(c.estados).map(([e, k]) => `${k} ${e.toLowerCase().replace("_", " ")}`).join(" · ")}
          </p>
        </Tarjeta>
        <Tarjeta className="p-5 lg:col-span-2">
          <Titulo enlace={`/presupuesto/planeacion${q}`} texto="Planeación">Egresos proyectados</Titulo>
          <Barras titulo="Egresos proyectados" filas={[
            { nombre: "Transporte", valor: n(egresos.transporte.proyectado) },
            { nombre: "Fondos", valor: n(egresos.fondos) + n(egresos.asignaciones_adicionales_fondos) },
            { nombre: "Gastos operativos", valor: n(egresos.gastos_operativos) },
          ].sort((a, b) => b.valor - a.valor)} />
          <h3 className="mt-6 mb-3 text-sm font-semibold">Ingresos proyectados</h3>
          <Barras titulo="Ingresos proyectados" filas={[
            { nombre: "Cuotas", valor: n(p.ingresos_proyectados.cuotas.proyectado) },
            { nombre: "Rifas", valor: n(p.ingresos_proyectados.rifas.proyectado) },
            ...p.ingresos_proyectados.supuestos.map((s) => ({ nombre: s.simulado ? `${s.nombre} (supuesto)` : s.nombre, valor: n(s.monto) })),
          ].sort((a, b) => b.valor - a.valor)} />
        </Tarjeta>
      </div>

      <div className="grid gap-6 lg:grid-cols-5">
        <Tarjeta className="p-5 lg:col-span-3">
          <Titulo enlace={`/presupuesto/caja${q}`} texto="Libro de caja">Flujo semanal de caja</Titulo>
          {t.flujo_semanal.length ? <GraficaFlujo datos={t.flujo_semanal} /> : <p className="py-8 text-center text-sm text-tenue">Sin movimientos de caja en el semestre.</p>}
        </Tarjeta>
        <Tarjeta className="p-5 lg:col-span-2">
          <Titulo enlace={`/presupuesto/aprobaciones${q}`} texto="Revisar">Pendientes de revisión</Titulo>
          <Pendientes t={t} />
        </Tarjeta>
      </div>

      <Tarjeta className="p-5">
        <Titulo enlace={`/presupuesto/fondos${q}`} texto="Ver fondos">Uso de los fondos</Titulo>
        <div className="mb-4 grid gap-4 text-sm sm:grid-cols-4">
          <Cifra k="Asignado" v={$(t.fondos.totales.asignado)} />
          <Cifra k="Gastado" v={$(t.fondos.totales.gastado)} />
          <Cifra k="Comprometido" v={$(t.fondos.totales.comprometido)} />
          <Cifra k="Disponible" v={$(t.fondos.totales.disponible)} />
        </div>
        {t.fondos.sin_responsable > 0 && <Aviso tono="aviso" className="mb-4">{t.fondos.sin_responsable} fondo(s) sin responsable asignado.</Aviso>}
        <ul className="grid gap-x-8 gap-y-3 md:grid-cols-2">
          {t.fondos.por_fondo.map((f) => (
            <li key={f.fondo_periodo_id} className="grid grid-cols-[minmax(9rem,1fr)_2fr_auto] items-center gap-3 text-sm">
              <span className="truncate">{f.nombre}</span>
              <Medidor valor={n(f.gastado) + n(f.comprometido)} total={n(f.asignado)} etiqueta={`Uso de ${f.nombre}`} />
              <span className="w-28 text-right tabular-nums" title="Disponible">{$(f.disponible)}</span>
            </li>
          ))}
        </ul>
      </Tarjeta>

      <Tarjeta className="p-5">
        <Titulo enlace={`/presupuesto/recaudacion${q}`} texto="Recaudación">Recaudación del semestre</Titulo>
        <div className="grid gap-4 text-sm sm:grid-cols-4">
          <Cifra k="Rifas" v={$(t.recaudacion.rifas)} />
          <Cifra k="Donativos" v={$(t.recaudacion.donativos)} />
          <Cifra k="Resultado de eventos" v={$(t.recaudacion.resultado_eventos)} />
          <Cifra k="Otros ingresos" v={$(t.recaudacion.otros)} />
        </div>
      </Tarjeta>
    </>
  );
}

function Titulo({ children, enlace, texto }: { children: ReactNode; enlace: string; texto: string }) {
  return (
    <div className="mb-4 flex items-center justify-between gap-2">
      <h2 className="text-lg font-semibold">{children}</h2>
      <Link to={enlace} className="inline-flex items-center gap-1 text-sm font-medium text-olivo hover:underline">
        {texto} <ArrowRight className="size-3.5" aria-hidden />
      </Link>
    </div>
  );
}

function Cifra({ k, v }: { k: string; v: string }) {
  return (
    <div>
      <p className="text-tenue">{k}</p>
      <p className="font-semibold tabular-nums">{v}</p>
    </div>
  );
}

function Pendientes({ t }: { t: DatosTablero }) {
  const p = t.pendientes;
  const q = `?periodo=${t.periodo}`;
  const filas: [string, number | string, string][] = [
    ["Comprobantes de pago por revisar", p.comprobantes_pago, `/presupuesto/aprobaciones${q}`],
    ["Reembolsos por revisar", p.reembolsos_por_revisar, `/presupuesto/aprobaciones${q}`],
    ["Reembolsos aprobados por pagar", p.reembolsos_por_pagar, `/presupuesto/aprobaciones${q}`],
    ["Gastos por comprobar", p.gastos_por_comprobar, `/presupuesto/aprobaciones${q}`],
    ["Salidas realizadas sin pagar", p.salidas_por_pagar, `/presupuesto/brigadas${q}#transporte`],
    ["Antecedentes sin ligar", p.antecedentes_sin_ligar, `/presupuesto/cobranza${q}#antecedentes`],
  ];
  const total = filas.reduce((s, f) => s + Number(f[1]), 0);
  if (total === 0) return <p className="py-6 text-center text-sm text-tenue">Nada pendiente. Todo está al día.</p>;
  return (
    <ul className="divide-y divide-borde/60 text-sm">
      {filas.filter((f) => Number(f[1]) > 0).map(([texto, cuenta, enlace]) => (
        <li key={texto}>
          <Link to={enlace} className="flex items-center justify-between gap-3 py-2.5 hover:text-bosque">
            <span>{texto}{texto.startsWith("Salidas") && ` (${$(p.transporte_por_pagar)})`}</span>
            <span className="rounded-full bg-aviso-fondo px-2.5 py-0.5 text-xs font-semibold text-aviso tabular-nums">{cuenta}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
