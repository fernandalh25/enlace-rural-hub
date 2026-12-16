// Borradores de captura en memoria (nunca en almacenamiento persistente).
// Si la sesión vence a media captura, el borrador se conserva y solo se recupera
// cuando vuelve a entrar la misma persona.

let duenio: number | null = null;
const datos = new Map<string, unknown>();

export const borradores = {
  guardar(usuarioId: number, clave: string, valor: unknown) {
    if (duenio !== usuarioId) datos.clear();
    duenio = usuarioId;
    datos.set(clave, valor);
  },
  leer<T>(usuarioId: number, clave: string): T | undefined {
    return duenio === usuarioId ? (datos.get(clave) as T | undefined) : undefined;
  },
  descartar(clave: string) {
    datos.delete(clave);
  },
  descartarTodo() {
    datos.clear();
    duenio = null;
  },
  conservarSoloDe(usuarioId: number) {
    if (duenio !== usuarioId) this.descartarTodo();
  },
};
