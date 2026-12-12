import { afterEach, describe, expect, it, vi } from "vitest";
import { alExpirarSesion, api, ErrorApi, tokenGuardado } from "@/api/cliente";
import { borradores } from "@/auth/borradores";

const responder = (estado: number, cuerpo: unknown) =>
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(cuerpo), { status: estado }));

/** Espera a que la promesa falle y devuelve el error. */
const fallo = (p: Promise<unknown>) => p.then(() => { throw new Error("debía fallar"); }, (e: ErrorApi) => e);

afterEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
});

describe("cliente de la API", () => {
  it("envía el token y usa rutas relativas", async () => {
    tokenGuardado.guardar("abc");
    const f = responder(200, { ok: true });
    await api("/catalogos");
    const [url, init] = f.mock.calls[0]!;
    expect(String(url)).toMatch(/\/api\/catalogos$/);
    expect((init!.headers as Record<string, string>).Authorization).toBe("Bearer abc");
  });

  it("muestra el mensaje de la API y conserva el cuerpo del 422", async () => {
    responder(422, { detalle: "Lote inválido", errores: [{ indice: 0, integrante_id: 4, detalle: "x" }] });
    const error = await fallo(api("/movimientos", { metodo: "POST", cuerpo: {} }));
    expect(error).toBeInstanceOf(ErrorApi);
    expect(error.message).toBe("Lote inválido");
    expect(error.cuerpo.errores).toHaveLength(1);
  });

  it("avisa cuando la sesión vence (401)", async () => {
    const vencida = vi.fn();
    alExpirarSesion(vencida);
    responder(401, { detalle: "Sesión vencida" });
    await api("/auth/me").catch(() => {});
    expect(vencida).toHaveBeenCalledOnce();
  });

  it("distingue la falta de red", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    const error = await fallo(api("/catalogos"));
    expect(error.esDeRed).toBe(true);
  });
});

describe("borradores", () => {
  it("solo los recupera la misma persona", () => {
    borradores.guardar(7, "lote", { a: 1 });
    expect(borradores.leer(7, "lote")).toEqual({ a: 1 });
    expect(borradores.leer(8, "lote")).toBeUndefined();
    borradores.conservarSoloDe(8);
    expect(borradores.leer(7, "lote")).toBeUndefined();
  });
});
