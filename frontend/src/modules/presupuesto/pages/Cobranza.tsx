import { useQuery } from "@tanstack/react-query";
import { HandCoins, UserCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { ListaPestanas, PanelPestana, Pestana, Pestanas } from "@/components/ui/pestanas";
import { Tarjeta } from "@/components/ui/tarjeta";
import { consultas, P, type FilaCuota, type ResumenCuotas } from "../api";
import { $, BarraFiltros, BotonAccion, Consulta, contiene, DialogoAccion, EncabezadoPagina, Estado, Filtro, Kpi, n, SelectorPeriodo, Tabla, usePeriodo } from "../components/base";
import { usePestana } from "../components/pestana";

export function Cobranza() {
  const sel = usePeriodo();
  const cuotas = useQuery({ ...consultas.cuotas(sel.periodo ?? ""), enabled: !!sel.periodo });
  const [pestana, setPestana] = usePestana("cuotas");
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Cobranza" descripcion="Cuotas, pagos, adeudos y saldos a favor de cada integrante." acciones={<SelectorPeriodo {...sel} />} />
      <Consulta consulta={sel.periodo ? cuotas : { ...cuotas, isPending: true }}>
        {(d) => (
          <>
            <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Resumen">
              <Kpi etiqueta="Cuotas del semestre" valor={$(d.totales.cuotas)} detalle={`${d.cuotas.length} personas`} />
              <Kpi etiqueta="Pagado" valor={$(d.totales.pagado)} detalle={n(d.totales.ajustes) ? `Ajustes ${$(d.totales.ajustes)}` : undefined} />
              <Kpi etiqueta="Pendiente" valor={$(d.totales.pendiente)} detalle={`Vencido ${$(d.totales.vencido)}`} tono={n(d.totales.vencido) > 0 ? "aviso" : undefined} />
              <Kpi etiqueta="Saldo a favor" valor={$(d.totales.saldo_a_favor)} detalle={`Adeudos anteriores ${$(d.totales.adeudo_anterior)}`} />
            </section>
            <Pestanas value={pestana} onValueChange={setPestana}>
              <ListaPestanas>
                <Pestana value="cuotas">Pagos y adeudos</Pestana>
                <Pestana value="sin-cuota">Sin cuota ({d.sin_cuota.length})</Pestana>
                <Pestana value="antecedentes">Antecedentes</Pestana>
              </ListaPestanas>
              <PanelPestana value="cuotas"><TablaCuotas d={d} /></PanelPestana>
              <PanelPestana value="sin-cuota"><SinCuota d={d} /></PanelPestana>
              <PanelPestana value="antecedentes"><Antecedentes /></PanelPestana>
            </Pestanas>
          </>
        )}
      </Consulta>
    </div>
  );
}

function TablaCuotas({ d }: { d: ResumenCuotas }) {
  const [busqueda, setBusqueda] = useState("");
  const [comunidad, setComunidad] = useState("");
  const [estado, setEstado] = useState("");
  const [soloVencidos, setSoloVencidos] = useState(false);
  const comunidades = [...new Set(d.cuotas.map((c) => c.comunidad))].sort();
  const filas = d.cuotas.filter((c) =>
    contiene(c.nombre, busqueda) && (!comunidad || c.comunidad === comunidad) && (!estado || c.estado === estado) && (!soloVencidos || n(c.vencido) > 0));
  return (
    <Tarjeta className="overflow-hidden">
      <BarraFiltros busqueda={busqueda} alBuscar={setBusqueda}>
        <Filtro etiqueta="Comunidad" valor={comunidad} alCambiar={setComunidad}>
          <option value="">Todas</option>
          {comunidades.map((c) => <option key={c}>{c}</option>)}
        </Filtro>
        <Filtro etiqueta="Estado" valor={estado} alCambiar={setEstado}>
          <option value="">Todos</option>
          <option value="SIN_PAGO">Sin pago</option>
          <option value="PARCIAL">Parcial</option>
          <option value="LIQUIDADO">Liquidado</option>
          <option value="CUOTA_CERO">Cuota $0</option>
        </Filtro>
        <label className="flex h-10 items-center gap-2 text-sm">
          <input type="checkbox" className="size-4 accent-bosque" checked={soloVencidos} onChange={(e) => setSoloVencidos(e.target.checked)} /> Con vencido
        </label>
        <span className="ml-auto self-center text-xs text-tenue">{filas.length} de {d.cuotas.length}</span>
      </BarraFiltros>
      <Tabla titulo="Cuotas, pagos y adeudos" clave={(c) => c.cuota_id} filas={filas} vacio="Sin resultados con estos filtros"
        columnas={[
          { titulo: "Integrante", celda: (c) => <Persona c={c} /> },
          { titulo: "Cuota", derecha: true, celda: (c) => <>{$(c.monto)}{(c.tipo === "ESPECIAL" || c.tipo === "ULTIMA_BRIGADA") && <span className="block text-xs text-tenue">{c.tipo === "ESPECIAL" ? "Especial" : "Última brigada"}</span>}</> },
          { titulo: "Pagado", derecha: true, celda: (c) => $(c.pagado) },
          { titulo: "Pendiente", derecha: true, celda: (c) => <>{$(c.pendiente)}{n(c.vencido) > 0 && <span className="block text-xs text-error">Vencido {$(c.vencido)}</span>}</> },
          { titulo: "Anterior / a favor", derecha: true, celda: (c) => <><span className={n(c.adeudo_anterior) > 0 ? "text-error" : ""}>{$(c.adeudo_anterior)}</span><span className="block text-xs text-exito">{n(c.saldo_a_favor) > 0 ? `${$(c.saldo_a_favor)} a favor` : ""}</span></> },
          { titulo: "Estado", celda: (c) => <div className="flex flex-col items-start gap-1"><Estado valor={c.estado} />{c.reportes_pendientes > 0 && <span className="text-xs text-aviso">{c.reportes_pendientes} comprobante(s) por revisar</span>}</div> },
          { titulo: "", celda: (c) => <AccionesFila c={c} /> },
        ]} />
    </Tarjeta>
  );
}

function Persona({ c }: { c: { integrante_id: number; nombre: string; comunidad: string; microproyecto: string | null; activo: boolean } }) {
  return (
    <div>
      <Link to={`/presupuesto/integrantes/${c.integrante_id}`} className="font-medium text-bosque hover:underline">{c.nombre}</Link>
      {!c.activo && <span className="ml-2 text-xs text-tenue">(inactivo)</span>}
      <span className="block text-xs text-tenue">{c.comunidad}{c.microproyecto ? ` · ${c.microproyecto}` : ""}</span>
    </div>
  );
}

export function DialogoPago({ integrante, abierto, alCambiar }: { integrante: { integrante_id: number; nombre: string }; abierto: boolean; alCambiar: (a: boolean) => void }) {
  return (
    <DialogoAccion abierto={abierto} alCambiar={alCambiar} titulo="Registrar pago" textoBoton="Registrar pago"
      descripcion={`Pago en caja de ${integrante.nombre}. Se aplica a los adeudos más antiguos; lo que sobre queda a favor.`}
      campos={[
        { nombre: "monto", etiqueta: "Monto recibido", tipo: "dinero", requerido: true },
        { nombre: "fecha", etiqueta: "Fecha del pago", tipo: "fecha", requerido: true, sinFuturo: true },
        { nombre: "referencia", etiqueta: "Referencia", tipo: "texto", ayuda: "Folio de transferencia o recibo." },
        { nombre: "nota", etiqueta: "Nota", tipo: "area" },
      ]}
      accion={(v) => ({ ruta: `${P}/pagos`, idempotente: true, cuerpo: { integrante_id: integrante.integrante_id, monto: v.monto, fecha: v.fecha, referencia: v.referencia || null, nota: v.nota || null } })} />
  );
}

function AccionesFila({ c }: { c: FilaCuota }) {
  const [pago, setPago] = useState(false);
  return (
    <div className="flex justify-end gap-2">
      <Boton tamano="sm" variante="secundario" onClick={() => setPago(true)}><HandCoins className="size-4" aria-hidden />Pago</Boton>
      <DialogoPago integrante={c} abierto={pago} alCambiar={setPago} />
    </div>
  );
}

function SinCuota({ d }: { d: ResumenCuotas }) {
  const [elegidos, setElegidos] = useState<Set<number>>(new Set());
  const [confirmar, setConfirmar] = useState(false);
  const activos = d.sin_cuota.filter((p) => p.activo);
  if (d.sin_cuota.length === 0) return <Aviso tono="exito">Todas las personas inscritas tienen su cuota del semestre.</Aviso>;
  const alternar = (id: number) => setElegidos((s) => { const t = new Set(s); if (t.has(id)) t.delete(id); else t.add(id); return t; });
  return (
    <div className="space-y-4">
      <Aviso tono="info">
        La cuota se asigna persona por persona: nunca a todo el padrón por omisión. Una cuota especial, de última brigada o de $0 lleva motivo.
      </Aviso>
      <Tarjeta className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-borde/60 p-4">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="size-4 accent-bosque" checked={elegidos.size > 0 && elegidos.size === activos.length}
              onChange={(e) => setElegidos(new Set(e.target.checked ? activos.map((p) => p.integrante_id) : []))} /> Elegir a todas las activas
          </label>
          <Boton tamano="sm" className="ml-auto" disabled={elegidos.size === 0} onClick={() => setConfirmar(true)}>
            <UserCheck className="size-4" aria-hidden /> Asignar cuota ordinaria ({elegidos.size})
          </Boton>
          <DialogoAccion abierto={confirmar} alCambiar={setConfirmar} titulo="Asignar cuota ordinaria" textoBoton="Asignar"
            descripcion={`Se crearán las parcialidades vigentes del semestre para ${elegidos.size} persona(s).`}
            confirmacion="Entiendo que las obligaciones se generan ahora y solo se corrigen con ajustes."
            campos={[]} alTerminar={() => setElegidos(new Set())}
            accion={() => ({ ruta: `${P}/semestres/${d.periodo}/cuotas`, cuerpo: { cuotas: [...elegidos].map((id) => ({ integrante_id: id, tipo: "ORDINARIA" })) } })} />
        </div>
        <Tabla titulo="Inscritas sin cuota" clave={(p) => p.integrante_id} filas={d.sin_cuota}
          columnas={[
            { titulo: "", className: "w-10", celda: (p) => p.activo ? <input type="checkbox" aria-label={`Elegir a ${p.nombre}`} className="size-4 accent-bosque" checked={elegidos.has(p.integrante_id)} onChange={() => alternar(p.integrante_id)} /> : null },
            { titulo: "Integrante", celda: (p) => <Persona c={p} /> },
            { titulo: "", celda: (p) => p.activo ? (
              <div className="flex justify-end">
                <BotonAccion texto="Cuota especial o $0" titulo="Cuota especial o de $0" descripcion={p.nombre}
                  campos={[
                    { nombre: "tipo", etiqueta: "Tipo", tipo: "seleccion", inicial: "ESPECIAL", opciones: [
                      { valor: "ESPECIAL", texto: "Especial (un solo pago)" }, { valor: "ULTIMA_BRIGADA", texto: "Última brigada" }, { valor: "CUOTA_CERO", texto: "Cuota de $0" }] },
                    { nombre: "monto", etiqueta: "Monto", tipo: "dinero", requerido: true, visible: (v) => v.tipo !== "CUOTA_CERO" },
                    { nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true },
                  ]}
                  accion={(v) => ({ ruta: `${P}/semestres/${d.periodo}/cuotas`, cuerpo: { cuotas: [{ integrante_id: p.integrante_id, tipo: v.tipo, monto: v.tipo === "CUOTA_CERO" ? null : v.monto, motivo: v.motivo }] } })} />
              </div>
            ) : <span className="text-xs text-tenue">Inactiva: no recibe cuota nueva</span> },
          ]} />
      </Tarjeta>
    </div>
  );
}

function Antecedentes() {
  const consulta = useQuery(consultas.antecedentes());
  const { periodo } = usePeriodo();
  const { data: personas } = useQuery({ ...consultas.cuotas(periodo ?? ""), enabled: !!periodo });
  const opciones = useMemo(() => [
    ...(personas?.cuotas ?? []).map((c) => ({ valor: String(c.integrante_id), texto: `${c.nombre} · ${c.comunidad}` })),
    ...(personas?.sin_cuota ?? []).map((c) => ({ valor: String(c.integrante_id), texto: `${c.nombre} · ${c.comunidad}` })),
  ].sort((a, b) => a.texto.localeCompare(b.texto, "es")), [personas]);
  return (
    <Tarjeta className="overflow-hidden">
      <p className="border-b border-borde/60 p-4 text-sm text-tenue">
        Saldos de semestres anteriores de personas que no están en el padrón. Al ligarlos, un saldo a favor se vuelve un pago histórico; un adeudo queda solo como dato.
      </p>
      <Consulta consulta={consulta} vacio={(d) => d.length === 0 && "No hay antecedentes"}>
        {(d) => (
          <Tabla titulo="Antecedentes fuera del padrón" clave={(a) => a.id} filas={d}
            columnas={[
              { titulo: "Nombre de origen", celda: (a) => <>{a.nombre_origen}<span className="block text-xs text-tenue">{a.comunidad ?? "—"} · {a.periodo}</span></> },
              { titulo: "Tipo", celda: (a) => a.tipo === "A_FAVOR" ? "Saldo a favor" : "Adeudo" },
              { titulo: "Monto", derecha: true, celda: (a) => $(a.monto) },
              { titulo: "Ligado a", celda: (a) => a.integrante ?? <span className="text-tenue">Sin ligar</span> },
              { titulo: "", celda: (a) => a.integrante_id ? null : (
                <div className="flex justify-end">
                  <BotonAccion texto="Ligar" titulo="Ligar antecedente" descripcion={`${a.nombre_origen}: ${a.tipo === "A_FAVOR" ? "saldo a favor" : "adeudo"} de ${$(a.monto)}.`}
                    confirmacion="Ligarlo no se puede deshacer desde la aplicación."
                    campos={[{ nombre: "integrante_id", etiqueta: "Integrante", tipo: "seleccion", requerido: true, opciones: [{ valor: "", texto: "Elige a la persona" }, ...opciones] }]}
                    accion={(v) => ({ ruta: `${P}/antecedentes/${a.id}/liga`, cuerpo: { integrante_id: Number(v.integrante_id) } })} />
                </div>
              ) },
            ]} />
        )}
      </Consulta>
    </Tarjeta>
  );
}

