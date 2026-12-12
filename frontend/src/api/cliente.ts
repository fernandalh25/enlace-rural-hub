// Cliente HTTP. Usa rutas relativas (/api/...): Nginx las envía a la API.

const CLAVE_TOKEN = "erh.token";

/** El token vive en sessionStorage: sobrevive a recargar la pestaña, no a cerrarla. */
export const tokenGuardado = {
  leer: (): string | null => sessionStorage.getItem(CLAVE_TOKEN),
  guardar: (token: string) => sessionStorage.setItem(CLAVE_TOKEN, token),
  borrar: () => sessionStorage.removeItem(CLAVE_TOKEN),
};

export class ErrorApi extends Error {
  readonly estado: number;
  readonly cuerpo: Record<string, unknown>;

  constructor(estado: number, mensaje: string, cuerpo: Record<string, unknown> = {}) {
    super(mensaje);
    this.estado = estado;
    this.cuerpo = cuerpo;
  }

  /** true si no hubo respuesta (sin red o la API no está levantada). */
  get esDeRed() {
    return this.estado === 0;
  }
}

/** Se llama cuando la API responde 401 (sesión vencida o inválida). */
let alExpirar: () => void = () => {};
export function alExpirarSesion(fn: () => void) {
  alExpirar = fn;
}

const MENSAJES: Record<number, string> = {
  403: "No tienes permiso para hacer esto.",
  404: "No encontrado.",
  429: "Demasiados intentos. Espera unos minutos.",
};

function mensajeDe(estado: number, cuerpo: Record<string, unknown>): string {
  if (typeof cuerpo.detalle === "string") return cuerpo.detalle;
  // Errores de validación de FastAPI: {"detail": [{"msg": ...}]}
  if (Array.isArray(cuerpo.detail)) return "Revisa los datos del formulario.";
  return MENSAJES[estado] ?? "Ocurrió un error inesperado. Intenta de nuevo.";
}

type Parametros = Record<string, string | number | boolean | undefined | null>;

export async function api<T>(
  ruta: string,
  opciones: { metodo?: string; cuerpo?: unknown; parametros?: Parametros; sinSesion?: boolean } = {},
): Promise<T> {
  const url = new URL(`/api${ruta}`, window.location.origin);
  for (const [clave, valor] of Object.entries(opciones.parametros ?? {})) {
    if (valor !== undefined && valor !== null && valor !== "") url.searchParams.set(clave, String(valor));
  }
  const cabeceras: Record<string, string> = { Accept: "application/json" };
  const token = tokenGuardado.leer();
  if (token && !opciones.sinSesion) cabeceras.Authorization = `Bearer ${token}`;
  if (opciones.cuerpo !== undefined) cabeceras["Content-Type"] = "application/json";

  let respuesta: Response;
  try {
    respuesta = await fetch(url, {
      method: opciones.metodo ?? "GET",
      headers: cabeceras,
      body: opciones.cuerpo === undefined ? undefined : JSON.stringify(opciones.cuerpo),
    });
  } catch {
    throw new ErrorApi(0, "No hay conexión con el servidor. Revisa tu red e intenta de nuevo.");
  }

  const cuerpo = await respuesta.json().catch(() => ({}));
  if (!respuesta.ok) {
    if (respuesta.status === 401 && !opciones.sinSesion) alExpirar();
    throw new ErrorApi(respuesta.status, mensajeDe(respuesta.status, cuerpo), cuerpo);
  }
  return cuerpo as T;
}
