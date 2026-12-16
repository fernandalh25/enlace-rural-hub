import type { ReactNode } from "react";
import { Aviso } from "@/components/ui/aviso";
import { Tarjeta } from "@/components/ui/tarjeta";
import { fecha } from "@/utils/formato";
import type { EstadoCuenta as Datos } from "../api";
import { $, Estado, Kpi, n, Tabla, VerArchivo } from "./base";

/**
 * Estado de cuenta de una persona: el resumen, sus parcialidades, pagos, ajustes,
 * comprobantes y rifas. `acciones` agrega botones por pago u obligación (solo Mesa).
 */
export function EstadoCuenta({ d, accionesPago, accionesObligacion, extra }: {
  d: Datos;
  accionesPago?: (p: Datos["pagos"][number]) => ReactNode;
  accionesObligacion?: (o: Datos["obligaciones"][number]) => ReactNode;
  extra?: ReactNode;
}) {
  const r = d.resumen;
  const cuota = r.cuota_actual;
  return (
    <div className="space-y-6">
      <section aria-label="Resumen" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi etiqueta={`Cuota ${d.periodo_actual ?? ""}`.trim()} valor={cuota ? $(cuota.monto) : "Sin cuota"}
          detalle={cuota ? <span className="inline-flex items-center gap-2">Pagado {$(cuota.pagado)} <Estado valor={cuota.estado} /></span> : "No tiene cuota asignada en el semestre"} />
        <Kpi etiqueta="Pendiente del semestre" valor={$(r.pendiente_semestre_actual)} tono={n(r.vencido) > 0 ? "aviso" : undefined}
          detalle={r.proximo_vencimiento ? `Próximo: ${$(r.proximo_vencimiento.monto)} el ${fecha(r.proximo_vencimiento.fecha)}` : n(r.vencido) > 0 ? `Vencido ${$(r.vencido)}` : "Sin vencimientos próximos"} />
        <Kpi etiqueta="Adeudos anteriores" valor={$(r.adeudo_anterior)} tono={n(r.adeudo_anterior) > 0 ? "error" : undefined} detalle="De semestres pasados" />
        <Kpi etiqueta="Saldo a favor" valor={$(r.saldo_a_favor)} detalle={`Total pagado ${$(r.total_pagado)}`} />
      </section>
      {n(r.saldo_pendiente_total) <= 0 && d.obligaciones.length > 0 && <Aviso tono="exito">Sin adeudos: todo está pagado.</Aviso>}
      {extra}

      <Tarjeta className="overflow-hidden">
        <h2 className="px-5 pt-5 text-lg font-semibold">Parcialidades y adeudos</h2>
        <Tabla titulo="Parcialidades y adeudos" clave={(o) => o.id} filas={d.obligaciones} vacio="Sin parcialidades"
          columnas={[
            { titulo: "Semestre", celda: (o) => o.periodo },
            { titulo: "Parcialidad", celda: (o) => `${o.numero}` },
            { titulo: "Vence", celda: (o) => fecha(o.fecha_vencimiento) },
            { titulo: "Monto", derecha: true, celda: (o) => <>{$(o.monto)}{n(o.ajustes) !== 0 && <span className="block text-xs text-tenue">Ajuste {$(o.ajustes)}</span>}</> },
            { titulo: "Pagado", derecha: true, celda: (o) => $(o.pagado) },
            { titulo: "Pendiente", derecha: true, celda: (o) => $(o.pendiente) },
            { titulo: "Estado", celda: (o) => <Estado valor={o.estado} /> },
            ...(accionesObligacion ? [{ titulo: "", celda: accionesObligacion }] : []),
          ]} />
      </Tarjeta>

      <Tarjeta className="overflow-hidden">
        <h2 className="px-5 pt-5 text-lg font-semibold">Historial de pagos</h2>
        <Tabla titulo="Historial de pagos" clave={(p) => p.id} filas={[...d.pagos].reverse()} vacio="Sin pagos registrados"
          columnas={[
            { titulo: "Fecha", celda: (p) => (p.fecha ? fecha(p.fecha) : "Histórico") },
            { titulo: "Origen", celda: (p) => (p.origen === "HISTORICO" ? `Carga ${p.periodo_recepcion ?? ""}` : "Caja") },
            { titulo: "Monto", derecha: true, celda: (p) => <span className={p.anulado ? "line-through" : ""}>{$(p.monto)}</span> },
            { titulo: "Aplicado", derecha: true, celda: (p) => $(p.aplicado) },
            { titulo: "A favor", derecha: true, celda: (p) => $(p.disponible) },
            { titulo: "Referencia", celda: (p) => p.anulado ? <Estado valor="ANULADO" /> : (p.referencia ?? "—") },
            ...(accionesPago ? [{ titulo: "", celda: accionesPago }] : []),
          ]} />
      </Tarjeta>

      <Tarjeta className="overflow-hidden">
        <h2 className="px-5 pt-5 text-lg font-semibold">Comprobantes enviados</h2>
        <Tabla titulo="Comprobantes de pago" clave={(c) => c.id} filas={d.reportes} vacio="Sin comprobantes enviados"
          columnas={[
            { titulo: "Enviado", celda: (c) => fecha(c.creado_en) },
            { titulo: "Pago del", celda: (c) => fecha(c.fecha_pago) },
            { titulo: "Monto", derecha: true, celda: (c) => $(c.monto) },
            { titulo: "Estado", celda: (c) => <div className="flex flex-col items-start gap-1"><Estado valor={c.estado} />{c.motivo_rechazo && <span className="text-xs text-error">{c.motivo_rechazo}</span>}</div> },
            { titulo: "Archivo", celda: (c) => <VerArchivo id={c.comprobante_id} texto="Ver" /> },
          ]} />
      </Tarjeta>

      {d.rifas.length > 0 && (
        <Tarjeta className="overflow-hidden">
          <h2 className="px-5 pt-5 text-lg font-semibold">Rifas</h2>
          <Tabla titulo="Rifas" clave={(r) => r.id} filas={d.rifas}
            columnas={[
              { titulo: "Rifa", celda: (r) => <>{r.rifa}<span className="block text-xs text-tenue">{r.periodo}{r.fecha_limite ? ` · entrega hasta el ${fecha(r.fecha_limite)}` : ""}</span></> },
              { titulo: "Boletos", derecha: true, celda: (r) => (r.cumplimiento_historico ? "—" : `${r.boletos_vendidos ?? 0} de ${r.boletos_asignados}`) },
              { titulo: "Entregado", derecha: true, celda: (r) => (r.cumplimiento_historico ? "—" : `${$(r.entregado)} de ${$(r.esperado)}`) },
              { titulo: "Cumplimiento", celda: (r) => <Estado valor={r.cumplimiento_historico ? "CUMPLIDO" : r.estado} texto={r.cumplimiento_historico ? "Cumplido (carga)" : undefined} /> },
            ]} />
        </Tarjeta>
      )}

      {d.ajustes.length > 0 && (
        <Tarjeta className="overflow-hidden">
          <h2 className="px-5 pt-5 text-lg font-semibold">Ajustes</h2>
          <Tabla titulo="Ajustes" clave={(a) => a.id} filas={d.ajustes}
            columnas={[
              { titulo: "Fecha", celda: (a) => fecha(a.creado_en) },
              { titulo: "Tipo", celda: (a) => a.tipo.replace("_", " ").toLowerCase() },
              { titulo: "Importe", derecha: true, celda: (a) => $(a.monto) },
              { titulo: "Saldo", derecha: true, celda: (a) => `${$(a.saldo_anterior)} → ${$(a.saldo_posterior)}` },
              { titulo: "Motivo", celda: (a) => a.motivo },
            ]} />
        </Tarjeta>
      )}
    </div>
  );
}
