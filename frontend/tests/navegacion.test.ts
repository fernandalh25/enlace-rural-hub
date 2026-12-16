import { describe, expect, it } from "vitest";
import type { Yo } from "@/api/tipos";
import { moduloDeRuta, navegacion } from "@/layouts/navegacion";

const base = (cambios: Partial<Yo>): Yo => ({
  usuario_id: 1,
  email: "x@demo.invalid",
  integrante: { id: 1, nombre: "Persona", comunidad: "Plomosas", microproyecto: "FAP" },
  es_administracion: false,
  rol: "MESA",
  alcance_puntos: "TODOS",
  puede_administrar: true,
  modulos: [{ codigo: "VOLUNTARIADO", nombre: "Voluntariado", descripcion: "", disponible: true, acceso: "EDICION" }],
  modulo_inicial: null,
  debe_cambiar_password: false,
  sesion_expira_en: null,
  ...cambios,
});

const textos = (yo: Yo) => navegacion(yo).map((e) => e.texto);

describe("navegación por rol (según /api/auth/me)", () => {
  it("Mesa ve integrantes y registro", () => {
    expect(textos(base({}))).toEqual(["Inicio", "Mi progreso", "Integrantes", "Registrar actividad"]);
  });
  it("la administración no tiene Mi progreso", () => {
    expect(textos(base({ integrante: null, es_administracion: true }))).toEqual(["Inicio", "Integrantes", "Registrar actividad"]);
  });
  it("coordinación solo consulta", () => {
    const yo = base({
      rol: "COORDINADOR",
      alcance_puntos: "EQUIPO",
      modulos: [{ codigo: "VOLUNTARIADO", nombre: "", descripcion: "", disponible: true, acceso: "LECTURA" }],
    });
    expect(textos(yo)).toEqual(["Inicio", "Mi progreso", "Integrantes"]);
  });
  it("voluntariado entra directo a Mi progreso", () => {
    const yo = base({
      rol: "VOLUNTARIADO",
      alcance_puntos: "PROPIO",
      modulo_inicial: "VOLUNTARIADO",
      modulos: [{ codigo: "VOLUNTARIADO", nombre: "", descripcion: "", disponible: true, acceso: "LECTURA" }],
    });
    expect(textos(yo)).toEqual(["Mi progreso"]);
  });
});

describe("navegación de Presupuesto", () => {
  const presupuesto = (acceso: "EDICION" | "LECTURA") => ({ codigo: "PRESUPUESTOS", nombre: "", descripcion: "", disponible: true, acceso });
  const en = (yo: Yo, fondosACargo = 0) => navegacion(yo, "PRESUPUESTOS", { fondosACargo }).map((e) => e.texto);

  it("el módulo sale de la ruta", () => {
    expect(moduloDeRuta("/presupuesto/cobranza")).toBe("PRESUPUESTOS");
    expect(moduloDeRuta("/voluntariado/integrantes")).toBe("VOLUNTARIADO");
  });
  it("Mesa administra todo el presupuesto", () => {
    expect(en(base({ modulos: [presupuesto("EDICION")] }))).toEqual([
      "Inicio", "Tablero", "Planeación", "Cobranza", "Aprobaciones", "Brigadas", "Fondos", "Gastos", "Recaudación", "Caja",
    ]);
  });
  it("coordinación con fondos a su cargo ve Mis fondos; sin fondos, solo lo propio", () => {
    const yo = base({ rol: "COORDINADOR", modulos: [presupuesto("LECTURA")] });
    expect(en(yo, 1)).toEqual(["Inicio", "Mis fondos", "Mi cuenta", "Reembolsos"]);
    expect(en(yo)).toEqual(["Inicio", "Mi cuenta", "Reembolsos"]);
  });
});
