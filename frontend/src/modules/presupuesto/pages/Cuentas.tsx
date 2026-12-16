import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, HandCoins, Receipt, Upload } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { Tarjeta } from "@/components/ui/tarjeta";
import { fecha } from "@/utils/formato";
import { consultas, F, P } from "../api";
import { $, BotonAccion, Consulta, EncabezadoPagina, Estado, n, Tabla, VerArchivo } from "../components/base";
import { EstadoCuenta } from "../components/EstadoCuenta";
import { DialogoPago } from "./Cobranza";

/** Mesa: estado de cuenta de cualquier integrante, con pagos, anulaciones y ajustes. */
export function EstadoCuentaMesa() {
  const id = Number(useParams().id);
  const consulta = useQuery(consultas.estadoCuenta(id));
  const [pago, setPago] = useState(false);
  return (
    <div className="space-y-6">
      <Link to="/presupuesto/cobranza" className="inline-flex items-center gap-1 text-sm text-olivo hover:underline"><ChevronLeft className="size-4" aria-hidden />Cobranza</Link>
      <Consulta consulta={consulta}>
        {(d) => (
          <>
            <EncabezadoPagina titulo={d.integrante.nombre}
              descripcion={`${d.integrante.comunidad}${d.integrante.microproyecto ? ` · ${d.integrante.microproyecto}` : ""}${d.integrante.activo ? "" : " · inactivo"}`}
              acciones={<>
                {n(d.resumen.saldo_a_favor) > 0 && (n(d.resumen.pendiente_semestre_actual) > 0 || n(d.resumen.adeudo_anterior) > 0) && (
                  <BotonAccion texto="Aplicar saldo a favor" titulo="Aplicar saldo a favor" campos={[]} textoBoton="Aplicar"
                    descripcion={`Aplica ${$(d.resumen.saldo_a_favor)} a los adeudos más antiguos.`}
                    accion={() => ({ ruta: `${P}/integrantes/${id}/aplicacion-saldo` })} />
                )}
                <Boton onClick={() => setPago(true)}><HandCoins className="size-4" aria-hidden />Registrar pago</Boton>
                <DialogoPago integrante={{ integrante_id: id, nombre: d.integrante.nombre }} abierto={pago} alCambiar={setPago} />
              </>} />
            <EstadoCuenta d={d}
              accionesPago={(p) => p.origen === "CAJA" && !p.anulado ? (
                <BotonAccion texto="Anular" variante="fantasma" titulo="Anular pago" peligro textoBoton="Anular pago"
                  descripcion={`${$(p.monto)} del ${fecha(p.fecha)}. Se quitan sus aplicaciones y el libro de caja registra un reverso.`}
                  confirmacion="Entiendo que la anulación no se puede deshacer."
                  campos={[{ nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true }]}
                  accion={(v) => ({ ruta: `${P}/pagos/${p.id}/anulacion`, cuerpo: { motivo: v.motivo } })} />
              ) : null}
              accionesObligacion={(o) => n(o.pendiente) > 0 ? (
                <BotonAccion texto="Ajustar" variante="fantasma" titulo="Ajuste de la parcialidad"
                  descripcion={`Parcialidad ${o.numero} de ${o.periodo}: pendiente ${$(o.pendiente)}. No mueve la caja.`}
                  campos={[
                    { nombre: "tipo", etiqueta: "Tipo", tipo: "seleccion", inicial: "CORRECCION", opciones: [
                      { valor: "CORRECCION", texto: "Corrección (importe con signo)" }, { valor: "REDONDEO", texto: "Redondeo (hasta −$1.00)" }, { valor: "CANCELACION", texto: "Cancelar el pendiente" }] },
                    { nombre: "monto", etiqueta: "Importe", tipo: "dineroConSigno", requerido: true, visible: (v) => v.tipo !== "CANCELACION", ayuda: "Negativo para reducir lo que debe; positivo para aumentarlo." },
                    { nombre: "motivo", etiqueta: "Motivo", tipo: "area", requerido: true },
                  ]}
                  accion={(v) => ({ ruta: `${P}/ajustes`, cuerpo: { tipo: v.tipo, obligacion_id: o.id, monto: v.tipo === "CANCELACION" ? null : v.monto, motivo: v.motivo } })} />
              ) : null} />
          </>
        )}
      </Consulta>
    </div>
  );
}

/** Voluntariado (y cualquier integrante): su propio estado de cuenta y sus comprobantes. */
export function MiCuenta() {
  const consulta = useQuery(consultas.miEstado());
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Mi cuenta" descripcion="Tu cuota, tus pagos y tus comprobantes. Solo tú y Mesa ven esta información."
        acciones={<BotonAccion variante="primario" tamano="md" icono={<Upload className="size-4" aria-hidden />} texto="Enviar comprobante de pago"
          titulo="Enviar comprobante de pago" descripcion="Mesa lo revisa; el pago cuenta cuando lo valida." textoBoton="Enviar"
          campos={[
            { nombre: "monto", etiqueta: "Monto que pagaste", tipo: "dinero", requerido: true },
            { nombre: "fecha_pago", etiqueta: "Fecha del pago", tipo: "fecha", requerido: true, sinFuturo: true },
            { nombre: "referencia", etiqueta: "Referencia o folio", tipo: "texto" },
            { nombre: "comprobante_id", etiqueta: "Comprobante", tipo: "archivo", requerido: true },
          ]}
          accion={(v) => ({ ruta: `${F}/yo/comprobantes-pago`, idempotente: true, cuerpo: { monto: v.monto, fecha_pago: v.fecha_pago, referencia: v.referencia || null, comprobante_id: Number(v.comprobante_id) } })} />} />
      <Consulta consulta={consulta}>
        {(d) => (
          <EstadoCuenta d={d} extra={d.reportes.some((r) => r.estado === "PENDIENTE") ? (
            <Aviso tono="info">Tienes comprobantes en revisión. Tu saldo cambia cuando Mesa los valida.</Aviso>
          ) : undefined} />
        )}
      </Consulta>
    </div>
  );
}

/** Reembolsos propios: facturas de gastos que la persona pagó de su bolsa. */
export function MisReembolsos() {
  const consulta = useQuery(consultas.misReembolsos());
  const fondos = useQuery(consultas.fondosReembolso());
  const opciones = fondos.data?.map((f) => ({ valor: String(f.fondo_periodo_id), texto: f.nombre })) ?? [];
  return (
    <div className="space-y-6">
      <EncabezadoPagina titulo="Reembolsos" descripcion="Pide el reembolso de un gasto del fondo de tu comunidad o microproyecto, con su factura o ticket."
        acciones={<BotonAccion variante="primario" tamano="md" icono={<Receipt className="size-4" aria-hidden />} texto="Pedir reembolso"
          disabled={opciones.length === 0} titulo="Pedir reembolso" textoBoton="Enviar solicitud"
          descripcion="Mesa la revisa y, si la aprueba, te paga y lo carga al fondo."
          campos={[
            { nombre: "fondo_periodo_id", etiqueta: "Fondo", tipo: "seleccion", requerido: true, inicial: opciones[0]?.valor ?? "", opciones },
            { nombre: "concepto", etiqueta: "¿En qué se gastó?", tipo: "area", requerido: true },
            { nombre: "monto", etiqueta: "Monto", tipo: "dinero", requerido: true },
            { nombre: "fecha_gasto", etiqueta: "Fecha del gasto", tipo: "fecha", requerido: true, sinFuturo: true },
            { nombre: "comprobante_id", etiqueta: "Factura o ticket", tipo: "archivo", requerido: true },
          ]}
          accion={(v) => ({ ruta: `${F}/yo/reembolsos`, idempotente: true, cuerpo: { fondo_periodo_id: Number(v.fondo_periodo_id), concepto: v.concepto, monto: v.monto, fecha_gasto: v.fecha_gasto, comprobante_id: Number(v.comprobante_id) } })} />} />
      {fondos.data && opciones.length === 0 && <Aviso tono="info">No hay fondos del semestre en tu comunidad a los que puedas pedir reembolso.</Aviso>}
      <Tarjeta className="overflow-hidden">
        <Consulta consulta={consulta} vacio={(d) => d.length === 0 && "Todavía no has pedido reembolsos"}>
          {(d) => (
            <Tabla titulo="Mis reembolsos" clave={(r) => r.id} filas={d}
              columnas={[
                { titulo: "Solicitado", celda: (r) => fecha(r.creado_en) },
                { titulo: "Concepto", celda: (r) => <>{r.concepto}<span className="block text-xs text-tenue">{r.fondo} · gasto del {fecha(r.fecha_gasto)}</span></> },
                { titulo: "Monto", derecha: true, celda: (r) => $(r.monto) },
                { titulo: "Estado", celda: (r) => <div className="flex flex-col items-start gap-1"><Estado valor={r.estado} />{r.motivo_rechazo && <span className="text-xs text-error">{r.motivo_rechazo}</span>}</div> },
                { titulo: "Factura", celda: (r) => <VerArchivo id={r.comprobante_id} texto="Ver" /> },
              ]} />
          )}
        </Consulta>
      </Tarjeta>
    </div>
  );
}
