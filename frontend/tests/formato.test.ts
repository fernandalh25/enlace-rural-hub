import { describe, expect, it } from "vitest";
import { fecha, pct, puntos, saldo } from "@/utils/formato";

describe("formato", () => {
  it("muestra puntos con 2 decimales", () => {
    expect(puntos(5.4)).toBe("5.40");
    expect(puntos(null)).toBe("—");
  });
  it("convierte fechas a dd/mm/aaaa sin desfase de zona horaria", () => {
    expect(fecha("2026-12-01")).toBe("01/12/2026");
    expect(fecha("2026-09-12T23:30:00-06:00")).toBe("12/09/2026");
  });
  it("lee el saldo: pendiente, cero o a favor", () => {
    expect(saldo(3.5)).toEqual({ texto: "3.50", estado: "pendiente" });
    expect(saldo(0).estado).toBe("cero");
    expect(saldo(-0.8)).toEqual({ texto: "0.80 a favor", estado: "favor" });
  });
  it("formatea porcentajes", () => {
    expect(pct(66)).toBe("66%");
    expect(pct(null)).toBe("—");
  });
});
