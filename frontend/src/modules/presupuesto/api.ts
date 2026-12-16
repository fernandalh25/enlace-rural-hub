// Contratos de /api/presupuesto (Mesa) y /api/finanzas (cada persona y sus fondos).
// El dinero llega como texto decimal ("1234.50"); se muestra con formato/dinero().
import { queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ErrorApi } from "@/api/cliente";
import { nuevoUuid } from "@/utils/uuid";

export type Dinero = string;
export const P = "/presupuesto";
export const F = "/finanzas";

// ------------------------------------------------------------------ Tipos

export interface Parcialidad { numero: number; fecha_limite: string; monto: Dinero; version: number }
export interface FondoSemestre {
  fondo_periodo_id: number; fondo_id: number; comunidad: string; microproyecto: string | null;
  asignacion_nueva: Dinero; arrastre_confirmado: Dinero | null; estado: string;
  responsables: { integrante_id: number; nombre: string }[];
}
export interface Semestre {
  periodo: string; estado_periodo: string; version: number; estado: "BORRADOR" | "APROBADO";
  estado_financiero: "ABIERTO" | "CERRADO"; aprobado_en: string | null; cerrado_en: string | null;
  cuota_total: Dinero; cupo_minimo: number; capacidad_habitual: number; fase_habilitada: boolean;
  parcialidades: Parcialidad[]; apertura_caja: { saldo_general_inicial: Dinero; referencia: string; confirmado_en: string } | null;
  gastos_operativos: { id: number; codigo: string; concepto: string; periodicidad: string; costo_unitario: Dinero; cantidad_semestre: string; activo: boolean }[];
  fondos: FondoSemestre[]; es_demo: boolean;
}
export interface SemestreResumen { periodo: string; estado: string; estado_financiero: string; estado_periodo: string; cuota_total: Dinero; version: number }
export interface Tarifa { id: number; comunidad_id: number; comunidad: string; tipo_brigada: TipoBrigada; plazas: number; monto: Dinero; incluye_iva: boolean; version: number; reemplazada_en: string | null }
export type TipoBrigada = "SIMPLE" | "DOBLE";
export interface LineaPlan {
  comunidad_id: number; comunidad: string; tipo_brigada: TipoBrigada; plazas: number; cantidad: number;
  version: number | null; programadas: number; realizadas: number; canceladas: number; por_programar: number;
  tarifa_id: number | null; tarifa_vigente: Dinero | null; costo_proyectado: Dinero;
}
export interface Salida {
  id: number; version: number; comunidad_id: number; comunidad: string; tipo_brigada: TipoBrigada; plazas: number;
  fecha_salida: string; fecha_regreso: string; participantes: number | null; personas_con_puntos: number;
  estado: "PROGRAMADA" | "REALIZADA" | "CANCELADA"; motivo_cancelacion: string | null; costo_previsto: Dinero;
  costo_real: Dinero | null; precio_confirmado: boolean; excepcion_cupo_motivo: string | null; pagada: boolean; simulado: boolean;
}
export interface Brigada {
  id: number; version: number; periodo: string; nombre: string; fecha_inicio: string; fecha_fin: string;
  estado: string; motivo_cancelacion: string | null; simulado: boolean; salidas: Salida[]; advertencias: string[];
}
export interface SemanaPorPagar {
  semana: string; total: Dinero;
  salidas: { id: number; brigada: string; comunidad: string; tipo_brigada: string; fecha_salida: string; participantes: number | null; costo_real: Dinero }[];
}
export interface Supuesto { codigo: string; nombre: string; descripcion: string | null; monto: Dinero; activo: boolean; simulado: boolean; version: number }
export interface Proyeccion {
  periodo: string; estado: string; estado_financiero: string; cuota_total: Dinero;
  ingresos_proyectados: {
    cuotas: { proyectado: Dinero; fuente: string; integrantes_activos: number; cuotas_de_inactivos_excluidas: number };
    rifas: { proyectado: Dinero; cumplimiento_historico: number };
    supuestos: { codigo: string; nombre: string; monto: Dinero; simulado: boolean }[];
    total_supuestos: Dinero; total: Dinero;
  };
  ingresos_recibidos: Record<"cuotas_historicas" | "cuotas_caja" | "rifas" | "donativos" | "ventas_eventos" | "otros" | "total", Dinero>;
  egresos_proyectados: {
    transporte: { proyectado: Dinero; programado: Dinero; realizado: Dinero; pagado: Dinero; salidas_canceladas: number; por_linea: LineaPlan[] };
    gastos_operativos: Dinero; fondos: Dinero; asignaciones_adicionales_fondos: Dinero; total: Dinero;
  };
  resultado_proyectado: Dinero; comprometido: Dinero;
  caja: { estado: "CONFIRMADA" | "POR_CONFIRMAR"; apertura: Dinero | null; entradas: Dinero; salidas: Dinero; movimientos_netos: Dinero; disponible: Dinero | null };
  linea_base: { revision: number; tipo: string; cifras: Record<string, { linea_base: Dinero; vigente: Dinero; diferencia: Dinero }> } | null;
  advertencias: string[];
}
export interface MetricasFondo {
  planeado: Dinero; arrastre_confirmado: Dinero | null; asignaciones_adicionales: Dinero; asignado: Dinero;
  entregado: Dinero; en_custodia: Dinero; gastado: Dinero; comprobado: Dinero; gastos_por_comprobar: number;
  comprometido: Dinero; reembolsos_pendientes: number; disponible: Dinero; porcentaje_usado: Dinero | null;
}
export interface Fondo extends MetricasFondo {
  fondo_periodo_id: number; fondo_id: number; periodo: string; tipo: "GENERAL" | "MICROPROYECTO";
  comunidad_id: number; comunidad: string; microproyecto: string | null; nombre: string; estado: string; version: number;
  responsables: { id: number; integrante_id: number; nombre: string; desde: string }[]; pendiente_de_asignacion: boolean;
}
export interface GastoDeFondo {
  id: number; categoria: string; fecha: string; descripcion: string; proveedor: string | null; monto: Dinero;
  monto_fondo: Dinero; comprobacion: "PENDIENTE" | "COMPROBADO"; comprobante_id: number | null; anulado: boolean;
  cuenta: string | null; custodio: string | null; version: number;
}
export interface Reembolso {
  id: number; solicitante_id: number; solicitante: string; fondo_periodo_id: number; fondo: string; monto: Dinero;
  concepto: string; fecha_gasto: string; comprobante_id: number; estado: "PENDIENTE" | "APROBADO" | "RECHAZADO" | "PAGADO";
  motivo_rechazo: string | null; gasto_id: number | null; creado_en: string; version: number;
}
export interface FondoDetalle extends Fondo {
  responsables_historial: { id: number; integrante_id: number; nombre: string; desde: string; hasta: string | null; motivo_retiro: string | null }[];
  custodias: { integrante_id: number; nombre: string; efectivo: Dinero }[];
  gastos: GastoDeFondo[];
  entregas: { id: number; tipo: "ENTREGA" | "DEVOLUCION"; fecha: string; monto: Dinero; custodio: string | null; referencia: string | null; es_reverso: boolean; revertido: boolean }[];
  reembolsos: Reembolso[];
  asignaciones: { id: number; origen: string; monto: Dinero; motivo: string; creado_en: string }[];
}
export interface FilaCuota {
  cuota_id: number; integrante_id: number; nombre: string; comunidad: string; microproyecto: string | null; activo: boolean;
  tipo: string; monto: Dinero; pagado: Dinero; ajustes: Dinero; pendiente: Dinero; vencido: Dinero;
  proximo_vencimiento: string | null; estado: "SIN_PAGO" | "PARCIAL" | "LIQUIDADO" | "CUOTA_CERO";
  adeudo_anterior: Dinero; saldo_a_favor: Dinero; reportes_pendientes: number; importada: boolean;
}
export interface ResumenCuotas {
  periodo: string; cuotas: FilaCuota[];
  sin_cuota: { integrante_id: number; nombre: string; comunidad: string; microproyecto: string | null; activo: boolean }[];
  estados: Record<string, number>; totales: Record<string, Dinero>;
}
export interface ReportePago {
  id: number; integrante_id: number; nombre: string; comunidad: string; monto: Dinero; fecha_pago: string;
  referencia: string | null; estado: "PENDIENTE" | "VALIDADO" | "RECHAZADO"; comprobante_id: number;
  motivo_rechazo: string | null; pago_id: number | null; pago_anulado: boolean; creado_en: string; version: number;
}
export interface EstadoCuenta {
  integrante: { id: number; nombre: string; comunidad: string; microproyecto: string | null; activo: boolean };
  periodo_actual: string | null;
  resumen: {
    cuota_actual: { periodo: string; tipo: string; monto: Dinero; motivo: string | null; pagado: Dinero; pendiente: Dinero; estado: string } | null;
    adeudo_anterior: Dinero; pendiente_semestre_actual: Dinero; vencido: Dinero; total_pagado: Dinero;
    saldo_a_favor: Dinero; saldo_pendiente_total: Dinero; proximo_vencimiento: { fecha: string; monto: Dinero } | null;
  };
  cuotas: { periodo: string; tipo: string; monto: Dinero; motivo: string | null; pagado: Dinero; pendiente: Dinero; estado: string }[];
  obligaciones: { id: number; periodo: string; numero: number; fecha_vencimiento: string | null; monto: Dinero; ajustes: Dinero; pagado: Dinero; pendiente: Dinero; estado: string; del_semestre_actual: boolean }[];
  pagos: { id: number; origen: "CAJA" | "HISTORICO"; fecha: string | null; monto: Dinero; periodo_recepcion: string | null; aplicado: Dinero; disponible: Dinero; anulado: boolean; referencia: string | null }[];
  ajustes: { id: number; tipo: string; monto: Dinero; saldo_anterior: Dinero; saldo_posterior: Dinero; motivo: string; creado_en: string }[];
  reportes: ReportePago[];
  rifas: { id: number; periodo: string; rifa: string; codigo: string; boletos_asignados: number; boletos_vendidos: number | null; estado: string; cumplimiento_historico: boolean; precio_boleto: Dinero; esperado: Dinero; entregado: Dinero; fecha_limite: string | null }[];
}
export interface Rifa {
  id: number; codigo: string; nombre: string; estado: string; boletos_por_integrante: number; precio_boleto: Dinero;
  fecha_anuncio: string | null; fecha_limite: string | null; fecha_sorteo: string | null; meta_recaudacion: Dinero | null;
  version: number; participaciones: number; cumplimiento_historico: number; boletos_asignados: number; boletos_vendidos: number;
  esperado: Dinero; recaudado: Dinero; por_estado: Record<"PENDIENTE" | "PARCIAL" | "CUMPLIDO", number>;
}
export interface RifaDetalle extends Rifa {
  detalle: { id: number; integrante_id: number; nombre: string; boletos_asignados: number; boletos_vendidos: number | null; estado: string; cumplimiento_historico: boolean; entregado: Dinero; esperado: Dinero; version: number }[];
}
export interface Ingreso { id: number; tipo: string; monto: Dinero; fecha: string; descripcion: string; evento: string | null; anulado: boolean; motivo_anulacion: string | null; asignado_a_fondos: Dinero; actividad_id: number | null; rifa_id: number | null; comprobante_id: number | null }
export interface Evento { id: number; nombre: string; fecha_inicio: string; fecha_fin: string; estado: string; motivo_cancelacion: string | null; version: number; ventas: Dinero; insumos: Dinero; resultado: Dinero; personas_con_puntos: number }
export interface Gasto {
  id: number; categoria: string; fecha: string; descripcion: string; proveedor: string | null; monto: Dinero;
  comprobacion: "PENDIENTE" | "COMPROBADO"; comprobante_id: number | null; anulado: boolean; cuenta: string | null;
  custodio: string | null; destinos: string[]; version: number;
}
export interface MovimientoCaja {
  id: number; fecha: string; tipo: "INGRESO" | "EGRESO" | "ENTREGA" | "DEVOLUCION"; cuenta: "CENTRAL" | "CUSTODIA";
  monto: Dinero; efecto_central: Dinero; efecto_custodia: Dinero; custodio: string | null; revierte_id: number | null;
  revertido: boolean; referencia: string | null; nota: string | null; comprobante_id: number | null; simulado: boolean;
  pago_id: number | null; ingreso_id: number | null; gasto_id: number | null;
}
export interface LibroCaja {
  periodo: string; apertura: { saldo_general_inicial: Dinero; saldo_central: Dinero | null; saldo_custodia: Dinero | null; referencia: string; confirmado_en: string } | null;
  filtrado: boolean; movimientos: MovimientoCaja[];
  totales: { entradas: Dinero; salidas: Dinero; neto_central: Dinero; central: Dinero | null; custodias: { integrante_id: number; nombre: string; efectivo: Dinero }[] };
}
export interface Pendientes {
  comprobantes_pago: number; reembolsos_por_revisar: number; reembolsos_por_pagar: number; gastos_por_comprobar: number;
  salidas_por_pagar: number; transporte_por_pagar: Dinero; antecedentes_sin_ligar: number;
}
export interface Tablero {
  periodo: string; proyeccion: Proyeccion;
  cuotas: { totales: Record<string, Dinero>; estados: Record<string, number>; personas: number; sin_cuota: number; porcentaje_cobrado: Dinero | null; por_vencimiento: { fecha: string | null; esperado: Dinero; pagado: Dinero; pendiente: Dinero }[] };
  fondos: { totales: Record<string, Dinero>; sin_responsable: number; por_fondo: (Pick<Fondo, "fondo_periodo_id" | "nombre" | "comunidad" | "microproyecto" | "asignado" | "gastado" | "comprometido" | "disponible" | "porcentaje_usado">)[] };
  recaudacion: Record<"rifas" | "donativos" | "ventas_eventos" | "insumos_eventos" | "resultado_eventos" | "otros", Dinero>;
  flujo_semanal: { semana: string; entradas: Dinero; salidas: Dinero }[];
  pendientes: Pendientes;
}
export interface Simulacion { actual: Proyeccion; simulada: Proyeccion; diferencia: Record<"ingresos" | "egresos" | "resultado", Dinero> }
export interface Antecedente { id: number; periodo: string; nombre_origen: string; comunidad: string | null; tipo: "ADEUDO" | "A_FAVOR"; monto: Dinero; situacion: string | null; nota: string | null; integrante_id: number | null; integrante: string | null; pago_id: number | null }
export interface MiResumen { integrante_id: number | null; administra_finanzas: boolean; periodo_actual: string | null; fondos_a_cargo: number; estado_cuenta: EstadoCuenta["resumen"] | null }
export interface Comprobante { id: number; tipo_mime: string; tamano_bytes: number; nombre_original: string | null }

// ------------------------------------------------------------------ Consultas

const q = <T,>(clave: unknown[], ruta: string, parametros?: Record<string, string | number | boolean | undefined>) =>
  queryOptions({ queryKey: ["presupuesto", ...clave], queryFn: () => api<T>(ruta, { parametros }) });

export const consultas = {
  semestres: () => q<SemestreResumen[]>(["semestres"], `${P}/semestres`),
  semestre: (p: string) => q<Semestre>(["semestre", p], `${P}/semestres/${p}`),
  tablero: (p: string) => q<Tablero>(["tablero", p], `${P}/semestres/${p}/tablero`),
  tarifas: (p: string) => q<Tarifa[]>(["tarifas", p], `${P}/semestres/${p}/tarifas`),
  plan: (p: string) => q<LineaPlan[]>(["plan", p], `${P}/semestres/${p}/plan`),
  supuestos: (p: string) => q<Supuesto[]>(["supuestos", p], `${P}/semestres/${p}/supuestos`),
  revisiones: (p: string) => q<{ numero: number; tipo: string; motivo: string | null; creado_en: string }[]>(["revisiones", p], `${P}/semestres/${p}/revisiones`),
  brigadas: (p: string) => q<Brigada[]>(["brigadas", p], `${P}/semestres/${p}/brigadas`),
  porPagar: (p: string) => q<SemanaPorPagar[]>(["por-pagar", p], `${P}/semestres/${p}/transporte/por-pagar`),
  cuotas: (p: string) => q<ResumenCuotas>(["cuotas", p], `${P}/semestres/${p}/cuotas`),
  estadoCuenta: (id: number) => q<EstadoCuenta>(["estado-cuenta", id], `${P}/integrantes/${id}/estado-cuenta`),
  reportes: (estado?: string) => q<ReportePago[]>(["reportes", estado ?? "todos"], `${P}/comprobantes-pago`, { estado }),
  antecedentes: () => q<Antecedente[]>(["antecedentes"], `${P}/antecedentes`),
  rifas: (p: string) => q<Rifa[]>(["rifas", p], `${P}/semestres/${p}/rifas`),
  rifa: (id: number) => q<RifaDetalle>(["rifa", id], `${P}/rifas/${id}`),
  ingresos: (p: string, tipo?: string) => q<Ingreso[]>(["ingresos", p, tipo ?? "todos"], `${P}/semestres/${p}/ingresos`, { tipo }),
  eventos: (p: string) => q<Evento[]>(["eventos", p], `${P}/semestres/${p}/eventos`),
  fondos: (p: string) => q<Fondo[]>(["fondos", p], `${P}/semestres/${p}/fondos`),
  gastos: (p: string, filtros: { categoria?: string; comprobacion?: string } = {}) =>
    q<Gasto[]>(["gastos", p, filtros], `${P}/semestres/${p}/gastos`, filtros),
  reembolsos: (estado?: string, periodo?: string) => q<Reembolso[]>(["reembolsos", estado ?? "todos", periodo ?? ""], `${P}/reembolsos`, { estado, periodo }),
  caja: (p: string, filtros: { desde?: string; hasta?: string; tipo?: string; cuenta?: string } = {}) =>
    q<LibroCaja>(["caja", p, filtros], `${P}/semestres/${p}/caja`, filtros),
  // Lo propio y los fondos a cargo (cualquier rol)
  yo: () => q<MiResumen>(["yo"], `${F}/yo`),
  miEstado: () => q<EstadoCuenta>(["yo", "estado-cuenta"], `${F}/yo/estado-cuenta`),
  misReembolsos: () => q<Reembolso[]>(["yo", "reembolsos"], `${F}/yo/reembolsos`),
  fondosReembolso: () => q<{ fondo_periodo_id: number; nombre: string }[]>(["yo", "fondos-reembolso"], `${F}/yo/fondos-reembolso`),
  misFondos: () => q<Fondo[]>(["yo", "fondos"], `${F}/fondos`),
  fondo: (id: number) => q<FondoDetalle>(["fondo", id], `${F}/fondos/${id}`),
};

// ------------------------------------------------------------------ Escrituras

export interface Accion { ruta: string; metodo?: "POST" | "PUT" | "PATCH"; cuerpo?: unknown; idempotente?: boolean }

/**
 * Una escritura. Al terminar invalida todo Presupuesto: las cifras dependen unas de otras
 * (un pago cambia la cobranza, el tablero, la caja y la proyección).
 * Con `idempotente`, cada envío lleva su `Idempotency-Key`: si la respuesta se pierde y la
 * API la recibió dos veces, no duplica el registro. El botón se deshabilita mientras envía.
 */
export function useAccion<R = unknown>() {
  const cliente = useQueryClient();
  return useMutation({
    mutationFn: ({ ruta, metodo = "POST", cuerpo, idempotente }: Accion) =>
      api<R>(ruta, { metodo, cuerpo, cabeceras: idempotente ? { "Idempotency-Key": nuevoUuid() } : undefined }),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ["presupuesto"] }),
  });
}

/** Sube un comprobante (PDF, JPEG, PNG o WebP, hasta 10 MB) y devuelve su id. */
export async function subirComprobante(archivo: File): Promise<Comprobante> {
  if (archivo.size > 10 * 1024 * 1024) throw new ErrorApi(413, "El archivo pasa de 10 MB.");
  return api<Comprobante>(`${F}/archivos`, {
    metodo: "POST",
    archivo,
    cabeceras: { "X-Nombre-Archivo": encodeURIComponent(archivo.name) },
  });
}

export const mensajeError = (e: unknown) => (e instanceof ErrorApi ? e.message : "No se pudo guardar.");

/** Detalles de un 422 con varias reglas incumplidas. */
export function erroresDe(e: unknown): string[] {
  if (!(e instanceof ErrorApi) || !Array.isArray(e.cuerpo.errores)) return [];
  return (e.cuerpo.errores as { detalle?: string; campo?: string }[]).map((x) => (x.campo ? `${x.campo}: ${x.detalle}` : String(x.detalle)));
}
