import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Aviso } from "@/components/ui/aviso";
import { ListaPestanas, PanelPestana, Pestana, Pestanas } from "@/components/ui/pestanas";
import { Tarjeta } from "@/components/ui/tarjeta";
import { fecha } from "@/utils/formato";
import { consultas, P } from "../api";
import { $, BarraFiltros, BotonAccion, Consulta, contiene, EncabezadoPagina, Estado, Filtro, Kpi, Medidor, n, SelectorPeriodo, Tabla, usePeriodo, VerArchivo } from "../components/base";
import { usePestana } from "../components/pestana";

const TIPOS: Record<string, string> = { RIFA: "Rifa", DONATIVO: "Donativo", VENTA_EVENTO: "Venta de evento", OTRO: "Otro" };

export function Recaudacion() {
  const sel = usePeriodo();
  const p = sel.periodo ?? "";
  const rifas = useQuery({ ...consultas.rifas(p), enabled: !!p });
  const ingresos = useQuery({ ...consultas.ingresos(p), enabled: !!p });
  const eventos = useQuery({ ...consultas.eventos(p), enabled: !!p });
  const fondos = useQuery({ ...consultas.fondos(p), enabled: !!p });
  const [pestana, setPestana] = usePestana("rifas");
  const [tipo, setTipo] = useState("");
  const [busqueda, setBusqueda] = useState("");
  const opcionesFondo = [{ valor: "", texto: "No asignarlo todavía" }, ...(fondos.data ?? []).map((f) => ({ valor: String(f.fondo_periodo_id), texto: f.nombre }))];
  const eventosVivos = (eventos.data ?? []).filter((e) => e.estado !== "CANCELADA");
  const suma = (t: string) => (ingresos.data ?? []).filter((i) => i.tipo === t && !i.anulado).reduce((s, i) => s + n(i.monto), 0);

  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Recaudación" descripcion="Rifas y su cumplimiento, donativos, ventas de eventos y otros ingresos."
        acciones={<>
          <SelectorPeriodo {...sel} />
          <BotonAccion texto="Registrar ingreso" variante="primario" tamano="md" icono={<Plus className="size-4" aria-hidden />} titulo="Registrar ingreso" textoBoton="Registrar"
            descripcion="Entra a la caja central. Un donativo se puede asignar a un fondo ahora o después."
            campos={[
              { nombre: "tipo", etiqueta: "Tipo", tipo: "seleccion", inicial: "DONATIVO", opciones: [{ valor: "DONATIVO", texto: "Donativo" }, { valor: "VENTA_EVENTO", texto: "Venta de un evento" }, { valor: "OTRO", texto: "Otro" }] },
              { nombre: "actividad_id", etiqueta: "Evento", tipo: "seleccion", requerido: true, visible: (v) => v.tipo === "VENTA_EVENTO",
                opciones: [{ valor: "", texto: eventosVivos.length ? "Elige el evento" : "Primero crea el evento" }, ...eventosVivos.map((e) => ({ valor: String(e.id), texto: e.nombre }))] },
              { nombre: "descripcion", etiqueta: "Descripción", tipo: "area", requerido: true },
              { nombre: "monto", etiqueta: "Monto", tipo: "dinero", requerido: true },
              { nombre: "fecha", etiqueta: "Fecha", tipo: "fecha", requerido: true, sinFuturo: true },
              { nombre: "fondo_periodo_id", etiqueta: "Asignar a un fondo", tipo: "seleccion", inicial: "", visible: (v) => (v.tipo ?? "DONATIVO") === "DONATIVO", opciones: opcionesFondo },
              { nombre: "monto_fondo", etiqueta: "Monto para el fondo", tipo: "dinero", visible: (v) => (v.tipo ?? "DONATIVO") === "DONATIVO" && !!v.fondo_periodo_id, ayuda: "Sin valor: todo el donativo." },
              { nombre: "comprobante_id", etiqueta: "Comprobante", tipo: "archivo" },
            ]}
            accion={(v) => ({ ruta: `${P}/semestres/${p}/ingresos`, idempotente: true, cuerpo: {
              tipo: v.tipo, descripcion: v.descripcion, monto: v.monto, fecha: v.fecha,
              actividad_id: v.tipo === "VENTA_EVENTO" ? Number(v.actividad_id) : null,
              fondo_periodo_id: v.tipo === "DONATIVO" && v.fondo_periodo_id ? Number(v.fondo_periodo_id) : null,
              monto_fondo: v.tipo === "DONATIVO" && v.fondo_periodo_id ? v.monto_fondo || v.monto : null,
              comprobante_id: v.comprobante_id ? Number(v.comprobante_id) : null,
            } })} />
        </>} />

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Resumen">
        <Kpi etiqueta="Rifas" valor={$(suma("RIFA"))} detalle={`Esperado ${$((rifas.data ?? []).reduce((s, r) => s + n(r.esperado), 0))}`} />
        <Kpi etiqueta="Donativos" valor={$(suma("DONATIVO"))} />
        <Kpi etiqueta="Resultado de eventos" valor={$((eventos.data ?? []).reduce((s, e) => s + n(e.resultado), 0))} detalle={`${eventosVivos.length} evento(s)`} />
        <Kpi etiqueta="Otros ingresos" valor={$(suma("OTRO"))} />
      </section>

      <Pestanas value={pestana} onValueChange={setPestana}>
        <ListaPestanas>
          <Pestana value="rifas">Rifas</Pestana>
          <Pestana value="eventos">Eventos</Pestana>
          <Pestana value="ingresos">Ingresos</Pestana>
        </ListaPestanas>
        <PanelPestana value="rifas" className="space-y-4">
          <div className="flex justify-end">
            <BotonAccion texto="Nueva rifa" icono={<Plus className="size-4" aria-hidden />} titulo="Nueva rifa" textoBoton="Crear"
              campos={[
                { nombre: "codigo", etiqueta: "Clave", tipo: "texto", requerido: true, ayuda: "Mayúsculas y números, por ejemplo R1." },
                { nombre: "nombre", etiqueta: "Nombre", tipo: "texto", requerido: true },
                { nombre: "boletos", etiqueta: "Boletos por integrante", tipo: "entero", requerido: true, min: 1 },
                { nombre: "precio", etiqueta: "Precio del boleto", tipo: "dinero", requerido: true },
                { nombre: "fecha_limite", etiqueta: "Fecha límite de entrega", tipo: "fecha", inicial: "" },
                { nombre: "fecha_sorteo", etiqueta: "Fecha del sorteo", tipo: "fecha", inicial: "" },
              ]}
              accion={(v) => ({ ruta: `${P}/semestres/${p}/rifas`, cuerpo: { codigo: v.codigo?.trim().toUpperCase(), nombre: v.nombre, boletos_por_integrante: Number(v.boletos), precio_boleto: v.precio, fecha_limite: v.fecha_limite || null, fecha_sorteo: v.fecha_sorteo || null } })} />
          </div>
          <Consulta consulta={rifas} vacio={(d) => d.length === 0 && "Sin rifas en el semestre"}>
            {(d) => (
              <ul className="grid gap-4 md:grid-cols-2">
                {d.map((r) => (
                  <li key={r.id}>
                    <Tarjeta className="p-5">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <Link to={`/presupuesto/rifas/${r.id}`} className="text-lg font-semibold text-bosque hover:underline">{r.nombre}</Link>
                          <p className="text-xs text-tenue">{r.codigo} · {r.boletos_por_integrante} boletos de {$(r.precio_boleto)}{r.fecha_limite ? ` · entrega hasta el ${fecha(r.fecha_limite)}` : ""}</p>
                        </div>
                        <Estado valor={r.estado} />
                      </div>
                      <div className="mt-4"><Medidor valor={n(r.recaudado)} total={n(r.esperado)} etiqueta={`Recaudado de ${r.nombre}`} /></div>
                      <p className="mt-2 text-sm"><strong className="tabular-nums">{$(r.recaudado)}</strong> <span className="text-tenue">de {$(r.esperado)}</span></p>
                      <p className="mt-1 text-xs text-tenue">
                        {r.por_estado.CUMPLIDO} cumplidas · {r.por_estado.PARCIAL} parciales · {r.por_estado.PENDIENTE} pendientes
                        {r.cumplimiento_historico > 0 && ` · ${r.cumplimiento_historico} con cumplimiento de la carga`}
                      </p>
                    </Tarjeta>
                  </li>
                ))}
              </ul>
            )}
          </Consulta>
        </PanelPestana>
        <PanelPestana value="eventos" className="space-y-4">
          <div className="flex justify-end">
            <BotonAccion texto="Nuevo evento" icono={<Plus className="size-4" aria-hidden />} titulo="Nuevo evento de recaudación" textoBoton="Crear"
              descripcion="Los puntos de quienes participan se registran en Voluntariado, ligados al evento."
              campos={[
                { nombre: "nombre", etiqueta: "Nombre", tipo: "texto", requerido: true },
                { nombre: "fecha_inicio", etiqueta: "Fecha de inicio", tipo: "fecha", requerido: true },
                { nombre: "fecha_fin", etiqueta: "Fecha de fin", tipo: "fecha", requerido: true },
              ]}
              accion={(v) => ({ ruta: `${P}/semestres/${p}/eventos`, idempotente: true, cuerpo: { nombre: v.nombre, fecha_inicio: v.fecha_inicio, fecha_fin: v.fecha_fin } })} />
          </div>
          <Tarjeta className="overflow-hidden">
            <Consulta consulta={eventos} vacio={(d) => d.length === 0 && "Sin eventos en el semestre"}>
              {(d) => (
                <Tabla titulo="Eventos de recaudación" clave={(e) => e.id} filas={d}
                  columnas={[
                    { titulo: "Evento", celda: (e) => <>{e.nombre}<span className="block text-xs text-tenue">{fecha(e.fecha_inicio)}{e.fecha_fin !== e.fecha_inicio ? ` a ${fecha(e.fecha_fin)}` : ""} · {e.personas_con_puntos} persona(s) con puntos</span></> },
                    { titulo: "Ventas", derecha: true, celda: (e) => $(e.ventas) },
                    { titulo: "Insumos", derecha: true, celda: (e) => $(e.insumos) },
                    { titulo: "Resultado", derecha: true, celda: (e) => <strong className={n(e.resultado) < 0 ? "text-error" : ""}>{$(e.resultado)}</strong> },
                    { titulo: "Estado", celda: (e) => <Estado valor={e.estado} /> },
                    { titulo: "", celda: (e) => e.estado === "PROGRAMADA" ? (
                      <div className="flex justify-end gap-2">
                        <BotonAccion texto="Realizado" titulo="Marcar como realizado" textoBoton="Marcar" campos={[]} accion={() => ({ ruta: `${P}/eventos/${e.id}`, metodo: "PATCH", cuerpo: { version: e.version, estado: "REALIZADA" } })} />
                        <BotonAccion texto="Cancelar" variante="fantasma" titulo="Cancelar evento" peligro textoBoton="Cancelar evento"
                          descripcion="Solo si no tiene ventas ni gastos vigentes."
                          campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
                          accion={(v) => ({ ruta: `${P}/eventos/${e.id}`, metodo: "PATCH", cuerpo: { version: e.version, estado: "CANCELADA", motivo: v.motivo } })} />
                      </div>
                    ) : null },
                  ]} />
              )}
            </Consulta>
          </Tarjeta>
        </PanelPestana>
        <PanelPestana value="ingresos">
          <Tarjeta className="overflow-hidden">
            <BarraFiltros busqueda={busqueda} alBuscar={setBusqueda} placeholder="Buscar descripción">
              <Filtro etiqueta="Tipo" valor={tipo} alCambiar={setTipo}>
                <option value="">Todos</option>
                {Object.entries(TIPOS).map(([k, t]) => <option key={k} value={k}>{t}</option>)}
              </Filtro>
            </BarraFiltros>
            <Consulta consulta={ingresos}>
              {(d) => (
                <Tabla titulo="Ingresos del semestre" clave={(i) => i.id} vacio="Sin ingresos con estos filtros"
                  filas={d.filter((i) => (!tipo || i.tipo === tipo) && contiene(i.descripcion, busqueda))}
                  columnas={[
                    { titulo: "Fecha", celda: (i) => fecha(i.fecha) },
                    { titulo: "Tipo", celda: (i) => TIPOS[i.tipo] ?? i.tipo },
                    { titulo: "Descripción", celda: (i) => <>{i.descripcion}{i.evento && <span className="block text-xs text-tenue">{i.evento}</span>}{i.anulado && <span className="block text-xs text-tenue">Anulado: {i.motivo_anulacion}</span>}</> },
                    { titulo: "Monto", derecha: true, celda: (i) => <span className={i.anulado ? "line-through" : ""}>{$(i.monto)}</span> },
                    { titulo: "A fondos", derecha: true, celda: (i) => (i.tipo === "DONATIVO" ? $(i.asignado_a_fondos) : "—") },
                    { titulo: "Comprobante", celda: (i) => <VerArchivo id={i.comprobante_id} texto="Ver" /> },
                    { titulo: "", celda: (i) => !i.anulado && i.tipo !== "RIFA" ? (
                      <BotonAccion texto="Anular" variante="fantasma" titulo="Anular ingreso" peligro textoBoton="Anular"
                        descripcion="El libro de caja registra un reverso. Un donativo asignado a un fondo no se anula: primero corrige la asignación."
                        confirmacion="Entiendo que la anulación no se puede deshacer."
                        campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
                        accion={(v) => ({ ruta: `${P}/ingresos/${i.id}/anulacion`, cuerpo: { motivo: v.motivo } })} />
                    ) : null },
                  ]} />
              )}
            </Consulta>
          </Tarjeta>
        </PanelPestana>
      </Pestanas>
    </div>
  );
}

/** Una rifa: la participación de cada integrante, sus entregas y su cumplimiento. */
export function DetalleRifa() {
  const id = Number(useParams().id);
  const consulta = useQuery(consultas.rifa(id));
  const [busqueda, setBusqueda] = useState("");
  const [estado, setEstado] = useState("");
  return (
    <div className="space-y-6">
      <Link to="/presupuesto/recaudacion" className="inline-flex items-center gap-1 text-sm text-olivo hover:underline"><ChevronLeft className="size-4" aria-hidden />Recaudación</Link>
      <Consulta consulta={consulta}>
        {(r) => (
          <>
            <EncabezadoPagina titulo={r.nombre} descripcion={`${r.codigo} · ${r.boletos_por_integrante} boletos de ${$(r.precio_boleto)} por integrante`}
              acciones={<>
                <Estado valor={r.estado} />
                <BotonAccion texto="Asignar participaciones" titulo="Asignar participaciones" textoBoton="Asignar" campos={[]}
                  descripcion="A todas las personas activas del semestre que aún no participan, con los boletos de la rifa."
                  accion={() => ({ ruta: `${P}/rifas/${r.id}/participaciones`, cuerpo: {} })} />
                <BotonAccion texto="Cambiar estado" titulo="Estado de la rifa" textoBoton="Guardar"
                  campos={[{ nombre: "estado", etiqueta: "Estado", tipo: "seleccion", inicial: r.estado, opciones: ["BORRADOR", "PUBLICADA", "CERRADA", "CANCELADA"].map((e) => ({ valor: e, texto: e.charAt(0) + e.slice(1).toLowerCase() })) }]}
                  accion={(v) => ({ ruta: `${P}/rifas/${r.id}`, metodo: "PATCH", cuerpo: { version: r.version, estado: v.estado } })} />
              </>} />
            <section className="grid gap-4 sm:grid-cols-3" aria-label="Resumen">
              <Kpi etiqueta="Recaudado" valor={$(r.recaudado)} detalle={`Esperado ${$(r.esperado)}`} />
              <Kpi etiqueta="Boletos vendidos" valor={`${r.boletos_vendidos} de ${r.boletos_asignados}`} />
              <Kpi etiqueta="Cumplieron" valor={`${r.por_estado.CUMPLIDO} de ${r.participaciones - r.cumplimiento_historico}`} detalle={`${r.por_estado.PARCIAL} parciales`} />
            </section>
            {r.cumplimiento_historico > 0 && <Aviso tono="info">{r.cumplimiento_historico} participación(es) vienen de la carga como cumplidas, sin dinero registrado: no se modifican.</Aviso>}
            <Tarjeta className="overflow-hidden">
              <BarraFiltros busqueda={busqueda} alBuscar={setBusqueda}>
                <Filtro etiqueta="Cumplimiento" valor={estado} alCambiar={setEstado}>
                  <option value="">Todos</option>
                  <option value="PENDIENTE">Pendiente</option>
                  <option value="PARCIAL">Parcial</option>
                  <option value="CUMPLIDO">Cumplido</option>
                </Filtro>
              </BarraFiltros>
              <Tabla titulo="Participaciones" clave={(x) => x.id} vacio="Sin participaciones"
                filas={r.detalle.filter((x) => contiene(x.nombre, busqueda) && (!estado || x.estado === estado))}
                columnas={[
                  { titulo: "Integrante", celda: (x) => x.nombre },
                  { titulo: "Boletos", derecha: true, celda: (x) => (x.cumplimiento_historico ? "—" : `${x.boletos_vendidos ?? 0} de ${x.boletos_asignados}`) },
                  { titulo: "Entregado", derecha: true, celda: (x) => (x.cumplimiento_historico ? "—" : `${$(x.entregado)} de ${$(x.esperado)}`) },
                  { titulo: "Estado", celda: (x) => <Estado valor={x.estado} texto={x.cumplimiento_historico ? "Cumplido (carga)" : undefined} /> },
                  { titulo: "", celda: (x) => x.cumplimiento_historico || x.estado === "CUMPLIDO" ? null : (
                    <BotonAccion texto="Registrar entrega" titulo="Entrega de boletos vendidos" textoBoton="Registrar"
                      descripcion={`Dinero que entrega ${x.nombre}. Entra a la caja central como ingreso de rifa.`}
                      campos={[
                        { nombre: "boletos", etiqueta: "Boletos vendidos que entrega", tipo: "entero", requerido: true, min: 1 },
                        { nombre: "monto", etiqueta: "Monto", tipo: "dinero", ayuda: `Sin valor: boletos × ${$(r.precio_boleto)}.` },
                        { nombre: "fecha", etiqueta: "Fecha", tipo: "fecha", requerido: true, sinFuturo: true },
                      ]}
                      accion={(v) => ({ ruta: `${P}/participaciones-rifa/${x.id}/entregas`, idempotente: true, cuerpo: { boletos: Number(v.boletos), monto: v.monto || null, fecha: v.fecha } })} />
                  ) },
                ]} />
            </Tarjeta>
          </>
        )}
      </Consulta>
    </div>
  );
}
