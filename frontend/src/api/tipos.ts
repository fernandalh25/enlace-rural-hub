// Contratos de la API (backend/app/schemas). Si cambian allá, se actualizan aquí.

export type CodigoRol =
  | "MESA"
  | "COORDINADOR"
  | "COORDINADOR_FAP"
  | "COORDINADOR_COMUNIDAD"
  | "VOLUNTARIADO";

export type CodigoTipo =
  | "BRIGADA_SIMPLE"
  | "BRIGADA_DOBLE"
  | "EVENTO_RECAUDACION"
  | "AUSENCIA_SIMPLE"
  | "AUSENCIA_DOBLE"
  | "AUSENCIA_EVENTO"
  | "FASE_CONTACTO"
  | "AJUSTE_PUNTOS";

export type Acceso = "LECTURA" | "EDICION";

export interface Token {
  token: string;
  tipo: string;
  expira_en: string;
  debe_cambiar_password: boolean;
}

export interface ModuloAcceso {
  codigo: string;
  nombre: string;
  descripcion: string;
  disponible: boolean;
  acceso: Acceso | null;
}

export interface Yo {
  usuario_id: number;
  email: string;
  integrante: { id: number; nombre: string; comunidad: string; microproyecto: string | null } | null;
  es_administracion: boolean;
  rol: CodigoRol;
  alcance_puntos: "TODOS" | "EQUIPO" | "COMUNIDAD" | "PROPIO";
  puede_administrar: boolean;
  modulos: ModuloAcceso[];
  modulo_inicial: string | null;
  debe_cambiar_password: boolean;
  sesion_expira_en: string | null;
}

export interface TipoCatalogo {
  codigo: CodigoTipo;
  nombre: string;
  unidad: string;
  puntos_por_unidad: number | null;
  cantidad_maxima_anual: number | null;
  cuenta_para_meta: boolean;
}

export interface Catalogos {
  periodo_abierto: string | null;
  fecha_corte: string | null;
  meta_semestre: number | null;
  comunidades: { id: number; nombre: string }[];
  microproyectos: { id: number; codigo: string }[];
  roles: { codigo: CodigoRol; nombre: string }[];
  tipos_movimiento: TipoCatalogo[];
}

export interface ElementoListado {
  id: number;
  nombre: string;
  activo: boolean;
  comunidad: string;
  microproyecto: string | null;
  rol: CodigoRol | null;
  puntos_iniciales: number | null;
  puntos_acumulados: number | null;
  puntos_pendientes: number | null;
}

export interface Listado {
  periodo: string;
  pagina: number;
  por_pagina: number;
  resumen: { personas: number; con_puntos_pendientes: number; promedio_pendientes: number | null };
  elementos: ElementoListado[];
}

export interface FiltrosListado {
  busqueda?: string;
  comunidad_id?: number;
  microproyecto_id?: number;
  rol?: CodigoRol;
  activo?: boolean;
  periodo?: string;
  pagina?: number;
  por_pagina?: number;
}

export interface Progreso {
  meta_liberacion: number;
  liberacion_pct: number;
  meta_semestre: number | null;
  puntos_semestre: number;
  semestre_pct: number | null;
  meta_semestre_cumplida: boolean;
}

export interface FilaResumen {
  tipo: CodigoTipo;
  nombre: string;
  unidad: string;
  valores: (number | null)[];
  total: number;
}

export interface Expediente {
  id: number;
  nombre: string;
  activo: boolean;
  comunidad: { id: number; nombre: string };
  microproyecto: { id: number; codigo: string; desde: string } | null;
  rol: { codigo: CodigoRol; nombre: string; desde: string } | null;
  periodo: string;
  saldo: {
    puntos_iniciales: number;
    puntos_acumulados: number;
    puntos_pendientes: number;
    origen: string;
  } | null;
  progreso: Progreso | null;
  resumen: { columnas: string[]; filas: FilaResumen[] };
  corte_importado: {
    periodo: string;
    inicio_origen: number;
    realizados_origen: number;
    debes_origen: number;
  } | null;
  puede_editar: boolean;
  administracion: {
    cuenta: { email: string; activo: boolean; debe_cambiar_password: boolean } | null;
    historial_roles: { codigo: CodigoRol; nombre: string; desde: string; hasta: string | null }[];
    historial_microproyectos: { codigo: string; desde: string; hasta: string | null }[];
  } | null;
}

export interface Cuenta {
  email: string;
  activo: boolean;
  debe_cambiar_password: boolean;
  /** Solo llega al crear la cuenta o al restablecer la contraseña. */
  password_temporal: string | null;
}

export type ClaseMovimiento ="REGISTRO" | "AJUSTE" | "REVERSO";

export interface Movimiento {
  id: number;
  integrante_id: number;
  periodo: string;
  tipo: CodigoTipo;
  tipo_nombre: string;
  clase: ClaseMovimiento;
  cantidad: number;
  peso_aplicado: number;
  puntos: number;
  fecha_actividad: string | null;
  motivo: string | null;
  lote_id: string | null;
  lote_descripcion: string | null;
  revierte_id: number | null;
  revertido: boolean;
  creado_en: string;
  creado_por_nombre: string | null;
}

export interface Historial {
  total: number;
  pagina: number;
  por_pagina: number;
  elementos: Movimiento[];
}

export interface ElementoLote {
  integrante_id: number;
  tipo: CodigoTipo;
  cantidad: number;
}

export interface NuevoLote {
  lote_id: string;
  descripcion: string;
  clase: "REGISTRO" | "AJUSTE";
  fecha_actividad?: string | null;
  motivo?: string | null;
  elementos: ElementoLote[];
}

export interface LoteRegistrado {
  lote_id: string;
  repetido: boolean;
  movimientos: Movimiento[];
}

export interface ErrorElemento {
  indice: number;
  integrante_id: number;
  detalle: string;
}

// Los mismos nombres que la tabla roles (migración 0002).
export const NOMBRE_ROL: Record<CodigoRol, string> = {
  MESA: "Mesa",
  COORDINADOR: "Coordinador",
  COORDINADOR_FAP: "Coordinador FAP",
  COORDINADOR_COMUNIDAD: "Coordinador de comunidad",
  VOLUNTARIADO: "Voluntariado",
};
