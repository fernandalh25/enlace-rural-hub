import { useQuery } from "@tanstack/react-query";
import { ArrowDownToLine, ArrowUpFromLine, ChevronLeft, Plus, Receipt, UserPlus } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useYo } from "@/auth/sesion";
import { Aviso } from "@/components/ui/aviso";
import { Tarjeta } from "@/components/ui/tarjeta";
import { fecha, pct } from "@/utils/formato";
import { consultas, F, P, type Fondo, type FondoDetalle } from "../api";
import { $, BarraFiltros, BotonAccion, Consulta, contiene, EncabezadoPagina, Estado, Filtro, Kpi, Medidor, n, SelectorPeriodo, Tabla, usePeriodo, VerArchivo } from "../components/base";

const esMesa = (yo: ReturnType<typeof useYo>) => yo.modulos.some((m) => m.codigo === "PRESUPUESTOS" && m.acceso === "EDICION");

/** Mesa: todos los fondos del semestre. */
export function Fondos() {
  const sel = usePeriodo();
  const consulta = useQuery({ ...consultas.fondos(sel.periodo ?? ""), enabled: !!sel.periodo });
  const [busqueda, setBusqueda] = useState("");
  const [tipo, setTipo] = useState("");
  const [sinResponsable, setSinResponsable] = useState(false);
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Fondos" descripcion="Presupuesto de cada comunidad y microproyecto: asignado, usado y disponible." acciones={<SelectorPeriodo {...sel} />} />
      <Consulta consulta={sel.periodo ? consulta : { ...consulta, isPending: true }} vacio={(d) => d.length === 0 && "El semestre no tiene fondos"}>
        {(d) => {
          const filas = d.filter((f) => (contiene(f.nombre, busqueda) || f.responsables.some((r) => contiene(r.nombre, busqueda))) && (!tipo || f.tipo === tipo) && (!sinResponsable || f.pendiente_de_asignacion));
          const total = (k: keyof Fondo) => d.reduce((s, f) => s + n(f[k] as string), 0);
          return (
            <>
              <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Totales">
                <Kpi etiqueta="Asignado" valor={$(total("asignado"))} detalle={`${d.length} fondos`} />
                <Kpi etiqueta="Gastado" valor={$(total("gastado"))} detalle={`Comprobado ${$(total("comprobado"))}`} />
                <Kpi etiqueta="Comprometido" valor={$(total("comprometido"))} detalle="Reembolsos aprobados sin pagar" />
                <Kpi etiqueta="Disponible" valor={$(total("disponible"))} detalle={`En custodia ${$(total("en_custodia"))}`} />
              </section>
              <Tarjeta className="overflow-hidden">
                <BarraFiltros busqueda={busqueda} alBuscar={setBusqueda} placeholder="Buscar fondo o responsable">
                  <Filtro etiqueta="Tipo" valor={tipo} alCambiar={setTipo}>
                    <option value="">Todos</option>
                    <option value="GENERAL">Comunidad</option>
                    <option value="MICROPROYECTO">Microproyecto</option>
                  </Filtro>
                  <label className="flex h-10 items-center gap-2 text-sm">
                    <input type="checkbox" className="size-4 accent-bosque" checked={sinResponsable} onChange={(e) => setSinResponsable(e.target.checked)} /> Sin responsable
                  </label>
                </BarraFiltros>
                <TablaFondos filas={filas} base="/presupuesto/fondos" />
              </Tarjeta>
            </>
          );
        }}
      </Consulta>
    </div>
  );
}

function TablaFondos({ filas, base }: { filas: Fondo[]; base: string }) {
  return (
    <Tabla titulo="Fondos del semestre" clave={(f) => f.fondo_periodo_id} filas={filas} vacio="Sin fondos con estos filtros"
      columnas={[
        { titulo: "Fondo", celda: (f) => <Link to={`${base}/${f.fondo_periodo_id}`} className="font-medium text-bosque hover:underline">{f.nombre}</Link> },
        { titulo: "Responsables", celda: (f) => f.responsables.length ? f.responsables.map((r) => r.nombre).join(", ") : <Estado valor="PENDIENTE" texto="Sin responsable" /> },
        { titulo: "Asignado", derecha: true, celda: (f) => $(f.asignado) },
        { titulo: "Uso", className: "min-w-40", celda: (f) => <div className="space-y-1"><Medidor valor={n(f.gastado) + n(f.comprometido)} total={n(f.asignado)} etiqueta={`Uso de ${f.nombre}`} /><span className="text-xs text-tenue">{f.porcentaje_usado ? pct(n(f.porcentaje_usado)) : "0%"} usado</span></div> },
        { titulo: "Disponible", derecha: true, celda: (f) => $(f.disponible) },
        { titulo: "Por revisar", celda: (f) => <span className="text-xs text-tenue">{[f.gastos_por_comprobar && `${f.gastos_por_comprobar} gasto(s)`, f.reembolsos_pendientes && `${f.reembolsos_pendientes} reembolso(s)`].filter(Boolean).join(" · ") || "—"}</span> },
      ]} />
  );
}

/** Coordinación: los fondos de los que es responsable. */
export function MisFondos() {
  const consulta = useQuery(consultas.misFondos());
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Mis fondos" descripcion="Los fondos a tu cargo: lo asignado, lo usado y lo disponible, con su historial de gastos." />
      <Consulta consulta={consulta} vacio={(d) => d.length === 0 && "No tienes fondos a tu cargo este semestre"}>
        {(d) => (
          <ul className="grid gap-4 md:grid-cols-2">
            {d.map((f) => (
              <li key={f.fondo_periodo_id}>
                <Link to={`/presupuesto/mis-fondos/${f.fondo_periodo_id}`} className="block rounded-tarjeta border border-borde/70 bg-superficie p-5 shadow-suave hover:border-olivo">
                  <div className="flex items-start justify-between gap-2">
                    <h2 className="text-lg font-semibold">{f.nombre}</h2>
                    <span className="text-xs text-tenue">{f.periodo}</span>
                  </div>
                  <div className="mt-3"><Medidor valor={n(f.gastado) + n(f.comprometido)} total={n(f.asignado)} etiqueta={`Uso de ${f.nombre}`} /></div>
                  <dl className="mt-3 grid grid-cols-3 gap-2 text-sm">
                    <div><dt className="text-tenue">Asignado</dt><dd className="font-semibold tabular-nums">{$(f.asignado)}</dd></div>
                    <div><dt className="text-tenue">Usado</dt><dd className="font-semibold tabular-nums">{$(n(f.gastado) + n(f.comprometido))}</dd></div>
                    <div><dt className="text-tenue">Disponible</dt><dd className="font-semibold tabular-nums">{$(f.disponible)}</dd></div>
                  </dl>
                  {(f.gastos_por_comprobar > 0 || n(f.en_custodia) > 0) && (
                    <p className="mt-3 text-xs text-aviso">
                      {[n(f.en_custodia) > 0 && `${$(f.en_custodia)} en custodia`, f.gastos_por_comprobar > 0 && `${f.gastos_por_comprobar} gasto(s) por comprobar`].filter(Boolean).join(" · ")}
                    </p>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Consulta>
    </div>
  );
}

/** Detalle de un fondo. Mesa administra; un responsable registra gastos y sube facturas. */
export function DetalleFondo() {
  const id = Number(useParams().id);
  const yo = useYo();
  const mesa = esMesa(yo);
  const consulta = useQuery(consultas.fondo(id));
  return (
    <div className="space-y-6">
      <Link to={mesa ? "/presupuesto/fondos" : "/presupuesto/mis-fondos"} className="inline-flex items-center gap-1 text-sm text-olivo hover:underline">
        <ChevronLeft className="size-4" aria-hidden />{mesa ? "Fondos" : "Mis fondos"}
      </Link>
      <Consulta consulta={consulta}>{(f) => <Contenido f={f} mesa={mesa} miId={yo.integrante?.id ?? null} />}</Consulta>
    </div>
  );
}

function Contenido({ f, mesa, miId }: { f: FondoDetalle; mesa: boolean; miId: number | null }) {
  const usado = n(f.gastado) + n(f.comprometido);
  const miCustodia = f.custodias.find((c) => c.integrante_id === miId);
  const soyResponsable = f.responsables.some((r) => r.integrante_id === miId);
  const gastosVigentes = f.gastos.filter((g) => !g.anulado);
  return (
    <>
      <EncabezadoPagina titulo={f.nombre} descripcion={`Semestre ${f.periodo} · ${f.tipo === "GENERAL" ? "fondo de la comunidad" : "fondo del microproyecto"}`}
        acciones={<>
          {mesa && <AccionesMesa f={f} />}
          {soyResponsable && (
            <BotonAccion variante="primario" tamano="md" icono={<Plus className="size-4" aria-hidden />} texto="Registrar gasto"
              disabled={!miCustodia || n(miCustodia.efectivo) <= 0}
              titulo="Gasto con efectivo del fondo" textoBoton="Registrar gasto"
              descripcion={`Pagado con el efectivo que tienes en custodia (${$(miCustodia?.efectivo ?? 0)}). Mesa lo revisa y lo marca como comprobado.`}
              campos={[
                { nombre: "descripcion", etiqueta: "¿En qué se gastó?", tipo: "area", requerido: true },
                { nombre: "monto", etiqueta: "Monto", tipo: "dinero", requerido: true },
                { nombre: "fecha", etiqueta: "Fecha", tipo: "fecha", requerido: true, sinFuturo: true },
                { nombre: "proveedor", etiqueta: "Proveedor", tipo: "texto" },
                { nombre: "comprobante_id", etiqueta: "Factura o ticket", tipo: "archivo" },
              ]}
              accion={(v) => ({ ruta: `${F}/fondos/${f.fondo_periodo_id}/gastos`, idempotente: true, cuerpo: { descripcion: v.descripcion, monto: v.monto, fecha: v.fecha, proveedor: v.proveedor || null, comprobante_id: v.comprobante_id ? Number(v.comprobante_id) : null } })} />
          )}
        </>} />

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Cifras del fondo">
        <Kpi etiqueta="Asignado" valor={$(f.asignado)} detalle={n(f.asignaciones_adicionales) ? `Incluye ${$(f.asignaciones_adicionales)} adicional` : `Planeado ${$(f.planeado)}`} />
        <Kpi etiqueta="Usado" valor={$(usado)} detalle={`Gastado ${$(f.gastado)} · comprometido ${$(f.comprometido)}`} />
        <Kpi etiqueta="Disponible" valor={$(f.disponible)} tono={n(f.disponible) <= 0 ? "aviso" : undefined} detalle={f.porcentaje_usado ? `${pct(n(f.porcentaje_usado))} usado` : undefined} />
        <Kpi etiqueta="En custodia" valor={$(f.en_custodia)} detalle={`Comprobado ${$(f.comprobado)} de ${$(f.gastado)}`} />
      </section>
      <Medidor valor={usado} total={n(f.asignado)} etiqueta={`Uso de ${f.nombre}`} />
      {f.arrastre_confirmado === null && mesa && <Aviso tono="info">El sobrante del semestre anterior está por confirmar (no se supone cero).</Aviso>}

      <div className="grid gap-6 lg:grid-cols-3">
        <Tarjeta className="p-5">
          <h2 className="mb-3 text-lg font-semibold">Responsables</h2>
          {f.responsables.length === 0 ? <p className="text-sm text-tenue">Sin responsable asignado.</p> : (
            <ul className="space-y-2 text-sm">
              {f.responsables.map((r) => {
                const efectivo = f.custodias.find((c) => c.integrante_id === r.integrante_id)?.efectivo ?? "0";
                return (
                  <li key={r.id} className="flex items-center justify-between gap-2">
                    <span>{r.nombre}<span className="block text-xs text-tenue">Desde {fecha(r.desde)} · {$(efectivo)} en custodia</span></span>
                    {mesa && (
                      <BotonAccion texto="Retirar" variante="fantasma" titulo="Retirar responsable" peligro textoBoton="Retirar"
                        descripcion={`${r.nombre} deja de ver y administrar este fondo. Si tiene efectivo, primero registra la devolución.`}
                        campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
                        accion={(v) => ({ ruta: `${P}/responsables/${r.id}/retiro`, cuerpo: { motivo: v.motivo } })} />
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {f.responsables_historial.some((r) => r.hasta) && (
            <details className="mt-3 text-xs text-tenue">
              <summary className="cursor-pointer">Responsables anteriores</summary>
              <ul className="mt-2 space-y-1">{f.responsables_historial.filter((r) => r.hasta).map((r) => <li key={r.id}>{r.nombre}: {fecha(r.desde)} a {fecha(r.hasta)}{r.motivo_retiro ? ` (${r.motivo_retiro})` : ""}</li>)}</ul>
            </details>
          )}
        </Tarjeta>
        <Tarjeta className="p-5 lg:col-span-2">
          <h2 className="mb-3 text-lg font-semibold">Entregas y devoluciones de efectivo</h2>
          <Tabla titulo="Entregas y devoluciones" clave={(e) => e.id} filas={f.entregas} vacio="Sin entregas de efectivo"
            columnas={[
              { titulo: "Fecha", celda: (e) => fecha(e.fecha) },
              { titulo: "Movimiento", celda: (e) => <>{e.es_reverso ? "Reverso de " : ""}{e.tipo === "ENTREGA" ? "Entrega" : "Devolución"}{e.revertido && <span className="ml-2"><Estado valor="ANULADO" texto="Revertida" /></span>}</> },
              { titulo: "Persona", celda: (e) => e.custodio ?? "—" },
              { titulo: "Monto", derecha: true, celda: (e) => $(e.monto) },
              ...(mesa ? [{ titulo: "", celda: (e: FondoDetalle["entregas"][number]) => !e.es_reverso && !e.revertido ? (
                <BotonAccion texto="Revertir" variante="fantasma" titulo="Revertir movimiento" peligro textoBoton="Revertir"
                  descripcion="Corrige un movimiento capturado por error con un reverso en el libro de caja."
                  campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
                  accion={(v) => ({ ruta: `${P}/movimientos-caja/${e.id}/reverso`, cuerpo: { motivo: v.motivo } })} />
              ) : null }] : []),
            ]} />
        </Tarjeta>
      </div>

      <Tarjeta className="overflow-hidden">
        <h2 className="px-5 pt-5 text-lg font-semibold">Gastos</h2>
        <Tabla titulo="Gastos del fondo" clave={(g) => g.id} filas={f.gastos} vacio="Sin gastos registrados"
          columnas={[
            { titulo: "Fecha", celda: (g) => fecha(g.fecha) },
            { titulo: "Concepto", celda: (g) => <>{g.descripcion}<span className="block text-xs text-tenue">{[g.proveedor, g.categoria === "REEMBOLSO" ? "Reembolso" : g.cuenta === "CUSTODIA" ? `Pagado por ${g.custodio}` : "Caja central"].filter(Boolean).join(" · ")}</span></> },
            { titulo: "Monto", derecha: true, celda: (g) => <span className={g.anulado ? "line-through" : ""}>{$(g.monto_fondo)}</span> },
            { titulo: "Estado", celda: (g) => <Estado valor={g.anulado ? "ANULADO" : g.comprobacion} texto={g.anulado ? "Anulado" : g.comprobacion === "PENDIENTE" ? "Por comprobar" : undefined} /> },
            { titulo: "Factura", celda: (g) => g.comprobante_id ? <VerArchivo id={g.comprobante_id} texto="Ver" /> : !g.anulado && g.comprobacion === "PENDIENTE" && (mesa || g.cuenta === "CUSTODIA") ? (
              <BotonAccion texto="Subir" variante="fantasma" icono={<Receipt className="size-4" aria-hidden />} titulo="Factura del gasto" textoBoton="Adjuntar"
                campos={[{ nombre: "comprobante_id", etiqueta: "Factura o ticket", tipo: "archivo", requerido: true }]}
                accion={(v) => ({ ruta: `${F}/gastos/${g.id}/comprobante`, metodo: "PUT", cuerpo: { version: g.version, comprobante_id: Number(v.comprobante_id) } })} />
            ) : <span className="text-xs text-tenue">—</span> },
          ]} />
        {gastosVigentes.length > 0 && <p className="px-5 pb-4 text-xs text-tenue">{gastosVigentes.length} gasto(s) vigentes · {f.gastos_por_comprobar} por comprobar</p>}
      </Tarjeta>

      {(f.reembolsos.length > 0 || f.asignaciones.length > 0) && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Tarjeta className="overflow-hidden">
            <h2 className="px-5 pt-5 text-lg font-semibold">Reembolsos</h2>
            <Tabla titulo="Reembolsos del fondo" clave={(r) => r.id} filas={f.reembolsos} vacio="Sin reembolsos"
              columnas={[
                { titulo: "Solicitante", celda: (r) => <>{r.solicitante}<span className="block text-xs text-tenue">{r.concepto}</span></> },
                { titulo: "Monto", derecha: true, celda: (r) => $(r.monto) },
                { titulo: "Estado", celda: (r) => <Estado valor={r.estado} /> },
              ]} />
          </Tarjeta>
          <Tarjeta className="overflow-hidden">
            <h2 className="px-5 pt-5 text-lg font-semibold">Asignaciones adicionales</h2>
            <Tabla titulo="Asignaciones adicionales" clave={(a) => a.id} filas={f.asignaciones} vacio="Sin asignaciones adicionales"
              columnas={[
                { titulo: "Fecha", celda: (a) => fecha(a.creado_en) },
                { titulo: "Origen", celda: (a) => <>{a.origen === "DONATIVO" ? "Donativo" : a.origen === "REASIGNACION" ? "Reasignación" : "Corrección"}<span className="block text-xs text-tenue">{a.motivo}</span></> },
                { titulo: "Monto", derecha: true, celda: (a) => $(a.monto) },
              ]} />
          </Tarjeta>
        </div>
      )}
    </>
  );
}

function AccionesMesa({ f }: { f: FondoDetalle }) {
  const { data: cuotas } = useQuery(consultas.cuotas(f.periodo));
  const { data: donativos } = useQuery(consultas.ingresos(f.periodo, "DONATIVO"));
  const personas = useMemo(() => [
    ...(cuotas?.cuotas ?? []), ...(cuotas?.sin_cuota ?? []),
  ].filter((p) => p.activo && !f.responsables.some((r) => r.integrante_id === p.integrante_id))
    .map((p) => ({ valor: String(p.integrante_id), texto: `${p.nombre} · ${p.comunidad}` }))
    .sort((a, b) => a.texto.localeCompare(b.texto, "es")), [cuotas, f.responsables]);
  const responsables = f.responsables.map((r) => ({ valor: String(r.integrante_id), texto: r.nombre }));
  const libres = (donativos ?? []).filter((d) => !d.anulado && n(d.monto) > n(d.asignado_a_fondos))
    .map((d) => ({ valor: String(d.id), texto: `${fecha(d.fecha)} · ${d.descripcion} (libre ${$(n(d.monto) - n(d.asignado_a_fondos))})` }));
  return (
    <>
      <BotonAccion texto="Responsable" icono={<UserPlus className="size-4" aria-hidden />} titulo="Asignar responsable" textoBoton="Asignar"
        descripcion="La persona verá este fondo, recibirá efectivo y registrará sus gastos."
        campos={[{ nombre: "integrante_id", etiqueta: "Integrante", tipo: "seleccion", requerido: true, opciones: [{ valor: "", texto: "Elige a la persona" }, ...personas] }]}
        accion={(v) => ({ ruta: `${P}/fondos/${f.fondo_id}/responsables`, cuerpo: { integrante_id: Number(v.integrante_id) } })} />
      <BotonAccion texto="Entregar efectivo" icono={<ArrowUpFromLine className="size-4" aria-hidden />} disabled={responsables.length === 0}
        titulo="Entregar efectivo" textoBoton="Registrar entrega" descripcion={`De la caja central a un responsable. No es gasto. Disponible: ${$(f.disponible)}.`}
        campos={[
          { nombre: "custodio_id", etiqueta: "Responsable", tipo: "seleccion", requerido: true, inicial: responsables[0]?.valor ?? "", opciones: responsables },
          { nombre: "monto", etiqueta: "Monto", tipo: "dinero", requerido: true },
          { nombre: "fecha", etiqueta: "Fecha", tipo: "fecha", requerido: true, sinFuturo: true },
          { nombre: "referencia", etiqueta: "Referencia", tipo: "texto" },
        ]}
        accion={(v) => ({ ruta: `${P}/fondos-semestre/${f.fondo_periodo_id}/custodia`, idempotente: true, cuerpo: { tipo: "ENTREGA", custodio_id: Number(v.custodio_id), monto: v.monto, fecha: v.fecha, referencia: v.referencia || null } })} />
      <BotonAccion texto="Devolución" icono={<ArrowDownToLine className="size-4" aria-hidden />} disabled={n(f.en_custodia) <= 0}
        titulo="Devolución de efectivo" textoBoton="Registrar devolución" descripcion="El responsable regresa a la caja central el efectivo que no usó."
        campos={[
          { nombre: "custodio_id", etiqueta: "Responsable", tipo: "seleccion", requerido: true, inicial: String(f.custodias.find((c) => n(c.efectivo) > 0)?.integrante_id ?? ""),
            opciones: f.custodias.filter((c) => n(c.efectivo) > 0).map((c) => ({ valor: String(c.integrante_id), texto: `${c.nombre} (${$(c.efectivo)})` })) },
          { nombre: "monto", etiqueta: "Monto", tipo: "dinero", requerido: true },
          { nombre: "fecha", etiqueta: "Fecha", tipo: "fecha", requerido: true, sinFuturo: true },
        ]}
        accion={(v) => ({ ruta: `${P}/fondos-semestre/${f.fondo_periodo_id}/custodia`, idempotente: true, cuerpo: { tipo: "DEVOLUCION", custodio_id: Number(v.custodio_id), monto: v.monto, fecha: v.fecha } })} />
      <BotonAccion texto="Ajustar asignación" titulo="Ajustar la asignación" textoBoton="Guardar"
        descripcion="Planeado del semestre, sobrante confirmado o una asignación adicional (donativo, reasignación o corrección)."
        campos={[
          { nombre: "modo", etiqueta: "Qué cambia", tipo: "seleccion", inicial: "PLANEADO", opciones: [
            { valor: "PLANEADO", texto: "Asignación planeada" }, { valor: "ARRASTRE", texto: "Sobrante del semestre anterior" },
            { valor: "DONATIVO", texto: "Asignar un donativo" }, { valor: "REASIGNACION", texto: "Reasignación (con signo)" }, { valor: "CORRECCION", texto: "Corrección (con signo)" }] },
          { nombre: "monto", etiqueta: "Monto", tipo: "dinero", requerido: true, visible: (v) => ["PLANEADO", "ARRASTRE", "DONATIVO"].includes(v.modo ?? "PLANEADO"),
            ayuda: "Planeado actual: " + $(f.planeado) },
          { nombre: "conSigno", etiqueta: "Importe", tipo: "dineroConSigno", requerido: true, visible: (v) => ["REASIGNACION", "CORRECCION"].includes(v.modo ?? "") },
          { nombre: "ingreso_id", etiqueta: "Donativo", tipo: "seleccion", requerido: true, visible: (v) => v.modo === "DONATIVO", opciones: [{ valor: "", texto: libres.length ? "Elige el donativo" : "No hay donativos libres" }, ...libres] },
          { nombre: "motivo", etiqueta: "Motivo", tipo: "area", visible: (v) => ["PLANEADO", "ARRASTRE"].includes(v.modo ?? "PLANEADO"), ayuda: "Obligatorio si el presupuesto ya está aprobado." },
          { nombre: "motivoAdicional", etiqueta: "Motivo", tipo: "area", requerido: true, visible: (v) => !["PLANEADO", "ARRASTRE"].includes(v.modo ?? "PLANEADO") },
        ]}
        accion={(v) => {
          if (v.modo === "PLANEADO" || v.modo === "ARRASTRE") {
            return { ruta: `${P}/fondos-semestre/${f.fondo_periodo_id}`, metodo: "PATCH", cuerpo: { version: f.version, [v.modo === "PLANEADO" ? "asignacion_nueva" : "arrastre_confirmado"]: v.monto, motivo: v.motivo || null } };
          }
          return { ruta: `${P}/fondos-semestre/${f.fondo_periodo_id}/asignaciones`, cuerpo: { origen: v.modo, monto: v.modo === "DONATIVO" ? v.monto : v.conSigno, ingreso_id: v.modo === "DONATIVO" ? Number(v.ingreso_id) : null, motivo: v.motivoAdicional } };
        }} />
    </>
  );
}
