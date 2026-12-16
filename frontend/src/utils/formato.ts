const numero = new Intl.NumberFormat("es-MX", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const porcentaje = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 1 });

/** Puntos con 2 decimales: 5.4 → "5.40". */
export function puntos(valor: number | null | undefined): string {
  return valor == null ? "—" : numero.format(valor);
}

export function pct(valor: number | null | undefined): string {
  return valor == null ? "—" : `${porcentaje.format(valor)}%`;
}

/** Fechas de la API (AAAA-MM-DD o ISO) → dd/mm/aaaa, sin desfase por zona horaria. */
export function fecha(valor: string | null | undefined): string {
  if (!valor) return "—";
  const [a, m, d] = valor.slice(0, 10).split("-");
  return `${d}/${m}/${a}`;
}

/** Saldo con su lectura: positivo = pendiente; cero = sin pendientes; negativo = a favor. */
export function saldo(valor: number | null | undefined): { texto: string; estado: "pendiente" | "cero" | "favor" | "vacio" } {
  if (valor == null) return { texto: "—", estado: "vacio" };
  if (valor > 0) return { texto: puntos(valor), estado: "pendiente" };
  if (valor === 0) return { texto: puntos(0), estado: "cero" };
  return { texto: `${puntos(-valor)} a favor`, estado: "favor" };
}

export function hoyISO(): string {
  const h = new Date();
  const dos = (n: number) => String(n).padStart(2, "0");
  return `${h.getFullYear()}-${dos(h.getMonth() + 1)}-${dos(h.getDate())}`;
}

export function iniciales(nombre: string): string {
  return nombre
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join("");
}

const pesos = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN", minimumFractionDigits: 2 });
const pesosCorto = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN", notation: "compact", maximumFractionDigits: 1 });

/** Dinero de la API (texto decimal) → "$1,234.50". */
export function dinero(valor: string | number | null | undefined): string {
  if (valor == null || valor === "") return "—";
  const n = Number(valor);
  return Number.isFinite(n) ? pesos.format(n) : "—";
}

/** Para ejes y espacios cortos: "$12.5 k". */
export function dineroCorto(valor: number): string {
  return Math.abs(valor) < 10_000 ? pesos.format(valor).replace(/\.00$/, "") : pesosCorto.format(valor);
}
