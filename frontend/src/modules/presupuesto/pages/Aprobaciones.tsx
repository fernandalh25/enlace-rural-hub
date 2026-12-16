import { useQuery } from "@tanstack/react-query";
import { Check, Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Tarjeta } from "@/components/ui/tarjeta";
import { ListaPestanas, PanelPestana, Pestana, Pestanas } from "@/components/ui/pestanas";
import { fecha } from "@/utils/formato";
import { consultas, F, P, type Gasto } from "../api";
import { $, BarraFiltros, BotonAccion, Consulta, contiene, EncabezadoPagina, Estado, Filtro, SelectorPeriodo, Tabla, usePeriodo, VerArchivo } from "../components/base";
import { usePestana } from "../components/pestana";

/** Bandeja de Mesa: lo que espera una decisión. */
export function Aprobaciones() {
  const sel = usePeriodo();
  const reportes = useQuery(consultas.reportes("PENDIENTE"));
  const reembolsos = useQuery({ ...consultas.reembolsos(undefined, sel.periodo), enabled: !!sel.periodo });
  const gastos = useQuery({ ...consultas.gastos(sel.periodo ?? "", { comprobacion: "PENDIENTE" }), enabled: !!sel.periodo });
  const [pestana, setPestana] = usePestana("comprobantes");
  const porRevisar = reembolsos.data?.filter((r) => r.estado === "PENDIENTE" || r.estado === "APROBADO") ?? [];
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Aprobaciones" descripcion="Comprobantes de pago, reembolsos y gastos que esperan revisión." acciones={<SelectorPeriodo {...sel} />} />
      <Pestanas value={pestana} onValueChange={setPestana}>
        <ListaPestanas>
          <Pestana value="comprobantes">Comprobantes de pago ({reportes.data?.length ?? "…"})</Pestana>
          <Pestana value="reembolsos">Reembolsos ({reembolsos.data ? porRevisar.length : "…"})</Pestana>
          <Pestana value="gastos">Gastos por comprobar ({gastos.data?.length ?? "…"})</Pestana>
        </ListaPestanas>
        <PanelPestana value="comprobantes">
          <Tarjeta className="overflow-hidden">
            <Consulta consulta={reportes} vacio={(d) => d.length === 0 && "No hay comprobantes por revisar"}>
              {(d) => (
                <Tabla titulo="Comprobantes de pago por revisar" clave={(r) => r.id} filas={d}
                  columnas={[
                    { titulo: "Integrante", celda: (r) => <><Link className="font-medium text-bosque hover:underline" to={`/presupuesto/integrantes/${r.integrante_id}`}>{r.nombre}</Link><span className="block text-xs text-tenue">{r.comunidad} · enviado el {fecha(r.creado_en)}</span></> },
                    { titulo: "Pago del", celda: (r) => fecha(r.fecha_pago) },
                    { titulo: "Monto", derecha: true, celda: (r) => $(r.monto) },
                    { titulo: "Referencia", celda: (r) => r.referencia ?? "—" },
                    { titulo: "Archivo", celda: (r) => <VerArchivo id={r.comprobante_id} texto="Ver" /> },
                    { titulo: "", celda: (r) => (
                      <div className="flex justify-end gap-2">
                        <BotonAccion texto="Validar" variante="primario" icono={<Check className="size-4" aria-hidden />} titulo="Validar comprobante" textoBoton="Validar y registrar pago"
                          descripcion={`Confirma que llegaron ${$(r.monto)} de ${r.nombre}. Se registra un pago con la fecha del comprobante y se aplica a sus adeudos.`}
                          campos={[{ nombre: "nota", etiqueta: "Nota", tipo: "area" }]}
                          accion={(v) => ({ ruta: `${P}/comprobantes-pago/${r.id}/validacion`, cuerpo: { version: r.version, nota: v.nota || null } })} />
                        <BotonAccion texto="Rechazar" variante="fantasma" titulo="Rechazar comprobante" peligro textoBoton="Rechazar"
                          descripcion="La persona verá el motivo y podrá enviar otro comprobante."
                          campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
                          accion={(v) => ({ ruta: `${P}/comprobantes-pago/${r.id}/rechazo`, cuerpo: { version: r.version, motivo: v.motivo } })} />
                      </div>
                    ) },
                  ]} />
              )}
            </Consulta>
          </Tarjeta>
        </PanelPestana>
        <PanelPestana value="reembolsos">
          <Tarjeta className="overflow-hidden">
            <Consulta consulta={reembolsos} vacio={() => porRevisar.length === 0 && "No hay reembolsos por revisar ni por pagar"}>
              {() => (
                <Tabla titulo="Reembolsos por revisar y por pagar" clave={(r) => r.id} filas={porRevisar}
                  columnas={[
                    { titulo: "Solicitante", celda: (r) => <>{r.solicitante}<span className="block text-xs text-tenue">{r.fondo} · {fecha(r.creado_en)}</span></> },
                    { titulo: "Concepto", celda: (r) => <>{r.concepto}<span className="block text-xs text-tenue">Gasto del {fecha(r.fecha_gasto)}</span></> },
                    { titulo: "Monto", derecha: true, celda: (r) => $(r.monto) },
                    { titulo: "Factura", celda: (r) => <VerArchivo id={r.comprobante_id} texto="Ver" /> },
                    { titulo: "Estado", celda: (r) => <Estado valor={r.estado} /> },
                    { titulo: "", celda: (r) => (
                      <div className="flex justify-end gap-2">
                        {r.estado === "PENDIENTE" ? (
                          <BotonAccion texto="Aprobar" variante="primario" titulo="Aprobar reembolso" textoBoton="Aprobar" campos={[]}
                            descripcion={`${$(r.monto)} quedan comprometidos en ${r.fondo} hasta pagarlos.`}
                            accion={() => ({ ruta: `${P}/reembolsos/${r.id}/aprobacion`, cuerpo: { version: r.version } })} />
                        ) : (
                          <BotonAccion texto="Pagar" variante="primario" titulo="Pagar reembolso" textoBoton="Registrar pago"
                            descripcion={`Sale ${$(r.monto)} de la caja central para ${r.solicitante} y se carga a ${r.fondo}.`}
                            confirmacion="Confirmo que el dinero ya se entregó o transfirió."
                            campos={[{ nombre: "fecha", etiqueta: "Fecha del pago", tipo: "fecha", requerido: true, sinFuturo: true }, { nombre: "referencia", etiqueta: "Referencia", tipo: "texto" }]}
                            accion={(v) => ({ ruta: `${P}/reembolsos/${r.id}/pago`, idempotente: true, cuerpo: { version: r.version, fecha: v.fecha, referencia: v.referencia || null } })} />
                        )}
                        <BotonAccion texto="Rechazar" variante="fantasma" titulo="Rechazar reembolso" peligro textoBoton="Rechazar"
                          campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
                          accion={(v) => ({ ruta: `${P}/reembolsos/${r.id}/rechazo`, cuerpo: { version: r.version, motivo: v.motivo } })} />
                      </div>
                    ) },
                  ]} />
              )}
            </Consulta>
          </Tarjeta>
        </PanelPestana>
        <PanelPestana value="gastos">
          <Tarjeta className="overflow-hidden">
            <Consulta consulta={gastos} vacio={(d) => d.length === 0 && "No hay gastos por comprobar"}>
              {(d) => <TablaGastos filas={d} />}
            </Consulta>
          </Tarjeta>
        </PanelPestana>
      </Pestanas>
    </div>
  );
}

const CATEGORIAS: Record<string, string> = {
  TRANSPORTE: "Transporte", PRESUPUESTO_COMUNIDAD: "Fondo de comunidad", PRESUPUESTO_MP: "Fondo de microproyecto",
  REEMBOLSO: "Reembolso", ADMINISTRATIVO: "Administrativo", INSUMOS_EVENTO: "Insumos de evento",
};

function TablaGastos({ filas }: { filas: Gasto[] }) {
  return (
    <Tabla titulo="Gastos" clave={(g) => g.id} filas={filas} vacio="Sin gastos con estos filtros"
      columnas={[
        { titulo: "Fecha", celda: (g) => fecha(g.fecha) },
        { titulo: "Concepto", celda: (g) => <>{g.descripcion}<span className="block text-xs text-tenue">{[CATEGORIAS[g.categoria], g.destinos.join(", "), g.cuenta === "CUSTODIA" ? `pagado por ${g.custodio}` : null, g.proveedor].filter(Boolean).join(" · ")}</span></> },
        { titulo: "Monto", derecha: true, celda: (g) => <span className={g.anulado ? "line-through" : ""}>{$(g.monto)}</span> },
        { titulo: "Estado", celda: (g) => <Estado valor={g.anulado ? "ANULADO" : g.comprobacion} texto={g.anulado ? "Anulado" : g.comprobacion === "PENDIENTE" ? "Por comprobar" : undefined} /> },
        { titulo: "Factura", celda: (g) => g.comprobante_id ? <VerArchivo id={g.comprobante_id} texto="Ver" /> : g.anulado ? "—" : (
          <BotonAccion texto="Subir" variante="fantasma" titulo="Factura del gasto" textoBoton="Adjuntar"
            campos={[{ nombre: "comprobante_id", etiqueta: "Factura o ticket", tipo: "archivo", requerido: true }]}
            accion={(v) => ({ ruta: `${F}/gastos/${g.id}/comprobante`, metodo: "PUT", cuerpo: { version: g.version, comprobante_id: Number(v.comprobante_id) } })} />
        ) },
        { titulo: "", celda: (g) => g.anulado ? null : (
          <div className="flex justify-end gap-2">
            {g.comprobacion === "PENDIENTE" && g.comprobante_id && (
              <BotonAccion texto="Comprobado" variante="primario" icono={<Check className="size-4" aria-hidden />} titulo="Marcar como comprobado" textoBoton="Marcar" campos={[]}
                descripcion="Revisaste la factura o el ticket y coincide con el gasto."
                accion={() => ({ ruta: `${P}/gastos/${g.id}/comprobacion`, cuerpo: { version: g.version } })} />
            )}
            {g.categoria !== "REEMBOLSO" && (
              <BotonAccion texto="Anular" variante="fantasma" titulo="Anular gasto" peligro textoBoton="Anular gasto"
                descripcion="Deja de contar en el fondo y el libro de caja registra un reverso."
                confirmacion="Entiendo que la anulación no se puede deshacer."
                campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
                accion={(v) => ({ ruta: `${P}/gastos/${g.id}/anulacion`, cuerpo: { version: g.version, motivo: v.motivo } })} />
            )}
          </div>
        ) },
      ]} />
  );
}

/** Mesa: todos los gastos del semestre y el registro de gastos de la caja central. */
export function Gastos() {
  const sel = usePeriodo();
  const [categoria, setCategoria] = useState("");
  const [comprobacion, setComprobacion] = useState("");
  const [busqueda, setBusqueda] = useState("");
  const consulta = useQuery({ ...consultas.gastos(sel.periodo ?? "", { categoria: categoria || undefined, comprobacion: comprobacion || undefined }), enabled: !!sel.periodo });
  const reembolsos = useQuery({ ...consultas.reembolsos(undefined, sel.periodo), enabled: !!sel.periodo });
  const fondos = useQuery({ ...consultas.fondos(sel.periodo ?? ""), enabled: !!sel.periodo });
  const semestre = useQuery({ ...consultas.semestre(sel.periodo ?? ""), enabled: !!sel.periodo });
  const eventos = useQuery({ ...consultas.eventos(sel.periodo ?? ""), enabled: !!sel.periodo });
  const [pestana, setPestana] = usePestana("gastos");
  const destinos = [
    ...(fondos.data ?? []).map((f) => ({ valor: `F${f.fondo_periodo_id}`, texto: `Fondo: ${f.nombre} (disponible ${$(f.disponible)})`, categoria: f.tipo === "GENERAL" ? "PRESUPUESTO_COMUNIDAD" : "PRESUPUESTO_MP" })),
    ...(semestre.data?.gastos_operativos ?? []).filter((g) => g.activo).map((g) => ({ valor: `O${g.codigo}`, texto: `Operación: ${g.concepto}`, categoria: "ADMINISTRATIVO" })),
    ...(eventos.data ?? []).filter((e) => e.estado !== "CANCELADA").map((e) => ({ valor: `E${e.id}`, texto: `Evento: ${e.nombre}`, categoria: "INSUMOS_EVENTO" })),
  ];
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Gastos y reembolsos" descripcion="Gastos del semestre por categoría, su comprobación y el historial de reembolsos."
        acciones={<>
          <SelectorPeriodo {...sel} />
          {sel.periodo && (
            <BotonAccion variante="primario" tamano="md" icono={<Plus className="size-4" aria-hidden />} texto="Registrar gasto" disabled={destinos.length === 0}
              titulo="Registrar gasto" textoBoton="Registrar" descripcion="Pagado desde la caja central. El transporte se paga desde Brigadas y los reembolsos desde Aprobaciones."
              campos={[
                { nombre: "destino", etiqueta: "Se carga a", tipo: "seleccion", requerido: true, opciones: [{ valor: "", texto: "Elige el fondo, gasto operativo o evento" }, ...destinos] },
                { nombre: "descripcion", etiqueta: "Concepto", tipo: "area", requerido: true },
                { nombre: "monto", etiqueta: "Monto", tipo: "dinero", requerido: true },
                { nombre: "fecha", etiqueta: "Fecha", tipo: "fecha", requerido: true, sinFuturo: true },
                { nombre: "proveedor", etiqueta: "Proveedor", tipo: "texto" },
                { nombre: "referencia", etiqueta: "Referencia del pago", tipo: "texto" },
                { nombre: "comprobante_id", etiqueta: "Factura o ticket", tipo: "archivo" },
              ]}
              accion={(v) => {
                const d = destinos.find((x) => x.valor === v.destino);
                if (!d) return null;
                const tipo = v.destino!.slice(0, 1);
                const clave = v.destino!.slice(1);
                const operativo = semestre.data?.gastos_operativos.find((g) => g.codigo === clave);
                const asignacion = tipo === "F" ? { fondo_periodo_id: Number(clave) } : tipo === "E" ? { actividad_id: Number(clave) } : { gasto_operativo_id: operativo?.id };
                return {
                  ruta: `${P}/semestres/${sel.periodo}/gastos`, idempotente: true,
                  cuerpo: { categoria: d.categoria, monto: v.monto, fecha: v.fecha, descripcion: v.descripcion, proveedor: v.proveedor || null, referencia: v.referencia || null,
                    comprobante_id: v.comprobante_id ? Number(v.comprobante_id) : null, asignaciones: [{ monto: v.monto, ...asignacion }] },
                };
              }} />
          )}
        </>} />
      <Pestanas value={pestana} onValueChange={setPestana}>
        <ListaPestanas>
          <Pestana value="gastos">Gastos</Pestana>
          <Pestana value="reembolsos">Reembolsos</Pestana>
        </ListaPestanas>
        <PanelPestana value="gastos">
          <Tarjeta className="overflow-hidden">
            <BarraFiltros busqueda={busqueda} alBuscar={setBusqueda} placeholder="Buscar concepto, proveedor o fondo">
              <Filtro etiqueta="Categoría" valor={categoria} alCambiar={setCategoria}>
                <option value="">Todas</option>
                {Object.entries(CATEGORIAS).map(([k, t]) => <option key={k} value={k}>{t}</option>)}
              </Filtro>
              <Filtro etiqueta="Comprobación" valor={comprobacion} alCambiar={setComprobacion}>
                <option value="">Todas</option>
                <option value="PENDIENTE">Por comprobar</option>
                <option value="COMPROBADO">Comprobados</option>
              </Filtro>
            </BarraFiltros>
            <Consulta consulta={sel.periodo ? consulta : { ...consulta, isPending: true }}>
              {(d) => <TablaGastos filas={d.filter((g) => contiene(`${g.descripcion} ${g.proveedor ?? ""} ${g.destinos.join(" ")}`, busqueda))} />}
            </Consulta>
          </Tarjeta>
        </PanelPestana>
        <PanelPestana value="reembolsos">
          <Tarjeta className="overflow-hidden">
            <Consulta consulta={reembolsos} vacio={(d) => d.length === 0 && "Sin reembolsos en el semestre"}>
              {(d) => (
                <Tabla titulo="Reembolsos del semestre" clave={(r) => r.id} filas={d}
                  columnas={[
                    { titulo: "Solicitado", celda: (r) => fecha(r.creado_en) },
                    { titulo: "Solicitante", celda: (r) => <>{r.solicitante}<span className="block text-xs text-tenue">{r.fondo}</span></> },
                    { titulo: "Concepto", celda: (r) => r.concepto },
                    { titulo: "Monto", derecha: true, celda: (r) => $(r.monto) },
                    { titulo: "Factura", celda: (r) => <VerArchivo id={r.comprobante_id} texto="Ver" /> },
                    { titulo: "Estado", celda: (r) => <div className="flex flex-col items-start gap-1"><Estado valor={r.estado} />{r.motivo_rechazo && <span className="text-xs text-error">{r.motivo_rechazo}</span>}</div> },
                  ]} />
              )}
            </Consulta>
          </Tarjeta>
        </PanelPestana>
      </Pestanas>
    </div>
  );
}
