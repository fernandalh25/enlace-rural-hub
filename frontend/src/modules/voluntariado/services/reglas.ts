import type { Catalogos, CodigoTipo, TipoCatalogo } from "@/api/tipos";
import { fecha as fmtFecha, hoyISO } from "@/utils/formato";

/** Actividades que se registran con "asistió / faltó" y su ausencia correspondiente. */
export const ACTIVIDADES: { tipo: CodigoTipo; ausencia: CodigoTipo | null }[] = [
  { tipo: "BRIGADA_SIMPLE", ausencia: "AUSENCIA_SIMPLE" },
  { tipo: "BRIGADA_DOBLE", ausencia: "AUSENCIA_DOBLE" },
  { tipo: "EVENTO_RECAUDACION", ausencia: "AUSENCIA_EVENTO" },
  { tipo: "FASE_CONTACTO", ausencia: null },
];

export const DIAS_FASE_MAX = 8;

export function tipoDe(catalogos: Catalogos | undefined, codigo: CodigoTipo): TipoCatalogo | undefined {
  return catalogos?.tipos_movimiento.find((t) => t.codigo === codigo);
}

/** Puntos estimados (informativos): la API calcula el valor definitivo. */
export function estimar(catalogos: Catalogos | undefined, codigo: CodigoTipo, cantidad: number): number | null {
  const peso = tipoDe(catalogos, codigo)?.puntos_por_unidad;
  return peso == null ? null : Math.round(peso * cantidad * 100) / 100;
}

/** La fecha debe ser posterior al corte del periodo y no estar en el futuro. */
export function validarFechaActividad(valor: string, catalogos: Catalogos | undefined): true | string {
  if (!valor) return "Indica la fecha de la actividad.";
  const corte = catalogos?.fecha_corte;
  if (corte && valor <= corte) {
    return `Debe ser posterior al ${fmtFecha(corte)}: las actividades hasta esa fecha ya vienen en la carga del semestre.`;
  }
  if (valor > hoyISO()) return "La fecha no puede estar en el futuro.";
  return true;
}

/** Día siguiente al corte, para el atributo min del calendario. */
export function minimoFecha(catalogos: Catalogos | undefined): string | undefined {
  const corte = catalogos?.fecha_corte;
  if (!corte) return undefined;
  const d = new Date(`${corte}T12:00:00`);
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 10);
}
