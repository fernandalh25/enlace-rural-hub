import { describe, expect, it, vi } from "vitest";
import type { Catalogos } from "@/api/tipos";
import { estimar, minimoFecha, validarFechaActividad } from "@/modules/voluntariado/services/reglas";

const catalogos = {
  periodo_abierto: "O26",
  fecha_corte: "2026-12-01",
  meta_semestre: 5,
  comunidades: [],
  microproyectos: [],
  roles: [],
  tipos_movimiento: [
    { codigo: "BRIGADA_SIMPLE", nombre: "Brigada simple", unidad: "", puntos_por_unidad: 0.7, cantidad_maxima_anual: null, cuenta_para_meta: true },
    { codigo: "AUSENCIA_SIMPLE", nombre: "Ausencia", unidad: "", puntos_por_unidad: -0.7, cantidad_maxima_anual: null, cuenta_para_meta: true },
    { codigo: "FASE_CONTACTO", nombre: "Fase", unidad: "día", puntos_por_unidad: 0.75, cantidad_maxima_anual: 8, cuenta_para_meta: false },
  ],
} as Catalogos;

describe("fecha de la actividad", () => {
  it("rechaza fechas iguales o anteriores al corte", () => {
    vi.setSystemTime(new Date("2026-12-15T12:00:00"));
    expect(validarFechaActividad("2026-12-01", catalogos)).toMatch(/posterior al 01\/12\/2026/);
    expect(validarFechaActividad("2026-11-20", catalogos)).not.toBe(true);
    expect(validarFechaActividad("2026-12-02", catalogos)).toBe(true);
  });
  it("rechaza fechas futuras y vacías", () => {
    vi.setSystemTime(new Date("2026-12-15T12:00:00"));
    expect(validarFechaActividad("2026-12-16", catalogos)).toMatch(/futuro/);
    expect(validarFechaActividad("", catalogos)).not.toBe(true);
  });
  it("el calendario empieza el día siguiente al corte", () => {
    expect(minimoFecha(catalogos)).toBe("2026-12-02");
  });
});

describe("impacto estimado", () => {
  it("usa los pesos del catálogo", () => {
    expect(estimar(catalogos, "BRIGADA_SIMPLE", 1)).toBe(0.7);
    expect(estimar(catalogos, "AUSENCIA_SIMPLE", 1)).toBe(-0.7);
    expect(estimar(catalogos, "FASE_CONTACTO", 5)).toBe(3.75);
  });
});
