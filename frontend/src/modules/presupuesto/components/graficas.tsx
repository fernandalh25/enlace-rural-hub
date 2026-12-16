// Gráficas del tablero, en SVG y sin dependencias. Reglas (skill dataviz): marcas delgadas
// (≤ 24 px) con el extremo redondeado y la base recta, cuadrícula de 1 px, leyenda con 2+
// series, información al pasar el puntero o con el teclado y una tabla con los mismos datos.
// Paleta validada contra el fondo blanco: verde #2e7d4f y azul #4f6fb0 (todas las pruebas
// pasan, incluida la de daltonismo); la pista del medidor es salvia, de la misma familia.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { dinero, dineroCorto, fecha } from "@/utils/formato";

export const VERDE = "#2e7d4f";
export const AZUL = "#4f6fb0";
const PISTA = "#c3d1b5";
const REJILLA = "#e7e4da";
const TEXTO = "#5f6b61";

function useAncho<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [ancho, setAncho] = useState(640);
  useEffect(() => {
    if (!ref.current) return;
    const o = new ResizeObserver(([e]) => setAncho(Math.max(280, Math.floor(e!.contentRect.width))));
    o.observe(ref.current);
    return () => o.disconnect();
  }, []);
  return [ref, ancho] as const;
}

/** Máximo "redondo" y sus marcas: 0, 1/4, 1/2, 3/4 y el máximo. */
function escala(maximo: number): number[] {
  if (maximo <= 0) return [0, 1];
  const paso = 10 ** Math.floor(Math.log10(maximo / 4));
  const bonito = [1, 2, 2.5, 5, 10].map((m) => m * paso).find((m) => m * 4 >= maximo) ?? paso * 10;
  return [0, 1, 2, 3, 4].map((i) => i * bonito);
}

/** Columna con el extremo de datos redondeado (4 px) y la base recta. */
function columna(x: number, base: number, ancho: number, alto: number, haciaArriba = true): string {
  if (alto <= 0) return "";
  const r = Math.min(4, ancho / 2, alto);
  if (haciaArriba) {
    const y = base - alto;
    return `M${x},${base}V${y + r}Q${x},${y} ${x + r},${y}H${x + ancho - r}Q${x + ancho},${y} ${x + ancho},${y + r}V${base}Z`;
  }
  const y = base + alto;
  return `M${x},${base}V${y - r}Q${x},${y} ${x + r},${y}H${x + ancho - r}Q${x + ancho},${y} ${x + ancho},${y - r}V${base}Z`;
}

function Leyenda({ series }: { series: { nombre: string; color: string }[] }) {
  return (
    <ul className="flex flex-wrap gap-4 text-xs text-tenue">
      {series.map((s) => (
        <li key={s.nombre} className="flex items-center gap-1.5">
          <span className="inline-block size-2.5 rounded-sm" style={{ background: s.color }} aria-hidden />
          {s.nombre}
        </li>
      ))}
    </ul>
  );
}

function Globo({ x, y, ancho, children }: { x: number; y: number; ancho: number; children: ReactNode }) {
  const izquierda = Math.min(Math.max(8, x - 90), ancho - 188);
  return (
    <div className="pointer-events-none absolute z-10 w-44 rounded-lg border border-borde bg-superficie px-3 py-2 text-xs shadow-lg" style={{ left: izquierda, top: Math.max(0, y - 8) }} role="status">
      {children}
    </div>
  );
}

function Fila({ color, nombre, valor }: { color: string; nombre: string; valor: string }) {
  return (
    <p className="flex items-center justify-between gap-2">
      <span className="flex items-center gap-1.5 text-tenue"><span className="inline-block h-0.5 w-3" style={{ background: color }} aria-hidden />{nombre}</span>
      <strong className="tabular-nums text-texto">{valor}</strong>
    </p>
  );
}

function VistaTabla({ titulo, encabezados, filas }: { titulo: string; encabezados: string[]; filas: string[][] }) {
  return (
    <details className="mt-3 text-sm">
      <summary className="cursor-pointer text-xs font-medium text-olivo">Ver como tabla</summary>
      <table className="mt-2 w-full">
        <caption className="sr-only">{titulo}</caption>
        <thead className="text-left text-xs text-tenue">
          <tr>{encabezados.map((e, i) => <th key={e} scope="col" className={i ? "py-1 text-right font-medium" : "py-1 font-medium"}>{e}</th>)}</tr>
        </thead>
        <tbody>
          {filas.map((f) => (
            <tr key={f[0]} className="border-t border-borde/60">
              {f.map((c, i) => <td key={i} className={i ? "py-1 text-right tabular-nums" : "py-1"}>{c}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

const M = { izq: 64, der: 12, arr: 12, aba: 28 };

/** Cobranza por fecha de vencimiento: lo pagado (verde) sobre lo esperado (pista clara). */
export function GraficaCobranza({ datos }: { datos: { fecha: string | null; esperado: string; pagado: string; pendiente: string }[] }) {
  const [ref, ancho] = useAncho<HTMLDivElement>();
  const [activo, setActivo] = useState<number | null>(null);
  const alto = 220;
  const marcas = escala(Math.max(...datos.map((d) => Number(d.esperado)), 0));
  const tope = marcas.at(-1)!;
  const interior = alto - M.arr - M.aba;
  const banda = (ancho - M.izq - M.der) / Math.max(1, datos.length);
  const grosor = Math.min(24, banda * 0.5);
  const y = (v: number) => M.arr + interior - (v / tope) * interior;
  const etiqueta = (d: (typeof datos)[number]) => (d.fecha ? fecha(d.fecha) : "Sin fecha");

  return (
    <div>
      <Leyenda series={[{ nombre: "Pagado", color: VERDE }, { nombre: "Esperado", color: PISTA }]} />
      <div ref={ref} className="relative mt-2">
        <svg width={ancho} height={alto} role="img" aria-label="Cobranza por fecha de vencimiento">
          {marcas.map((m) => (
            <g key={m}>
              <line x1={M.izq} x2={ancho - M.der} y1={y(m)} y2={y(m)} stroke={REJILLA} />
              <text x={M.izq - 8} y={y(m)} dy="0.32em" textAnchor="end" fontSize={11} fill={TEXTO} className="tabular-nums">{dineroCorto(m)}</text>
            </g>
          ))}
          {datos.map((d, i) => {
            const x = M.izq + i * banda + (banda - grosor) / 2;
            const base = M.arr + interior;
            const esperado = Number(d.esperado);
            const pagado = Math.min(Number(d.pagado), esperado);
            return (
              <g key={i}
                tabIndex={0}
                aria-label={`${etiqueta(d)}: esperado ${dinero(d.esperado)}, pagado ${dinero(d.pagado)}`}
                onPointerEnter={() => setActivo(i)} onPointerLeave={() => setActivo(null)} onFocus={() => setActivo(i)} onBlur={() => setActivo(null)}
                className="outline-none">
                <rect x={M.izq + i * banda} y={M.arr} width={banda} height={interior} fill="transparent" />
                <path d={columna(x, base, grosor, (esperado / tope) * interior)} fill={PISTA} opacity={activo === i ? 0.8 : 0.55} />
                <path d={columna(x, base, grosor, (pagado / tope) * interior)} fill={VERDE} opacity={activo === null || activo === i ? 1 : 0.75} />
                <text x={x + grosor / 2} y={alto - 8} textAnchor="middle" fontSize={11} fill={TEXTO}>{etiqueta(d)}</text>
              </g>
            );
          })}
        </svg>
        {activo !== null && datos[activo] && (
          <Globo x={M.izq + activo * banda + banda / 2} y={y(Number(datos[activo]!.esperado))} ancho={ancho}>
            <p className="mb-1 font-medium text-texto">Vence {etiqueta(datos[activo]!)}</p>
            <Fila color={VERDE} nombre="Pagado" valor={dinero(datos[activo]!.pagado)} />
            <Fila color={PISTA} nombre="Esperado" valor={dinero(datos[activo]!.esperado)} />
            <Fila color={TEXTO} nombre="Pendiente" valor={dinero(datos[activo]!.pendiente)} />
          </Globo>
        )}
      </div>
      <VistaTabla titulo="Cobranza por vencimiento" encabezados={["Vencimiento", "Esperado", "Pagado", "Pendiente"]}
        filas={datos.map((d) => [etiqueta(d), dinero(d.esperado), dinero(d.pagado), dinero(d.pendiente)])} />
    </div>
  );
}

/** Flujo de caja por semana: entradas hacia arriba (verde) y salidas hacia abajo (azul). */
export function GraficaFlujo({ datos }: { datos: { semana: string; entradas: string; salidas: string }[] }) {
  const [ref, ancho] = useAncho<HTMLDivElement>();
  const [activo, setActivo] = useState<number | null>(null);
  const alto = 240;
  const maximo = Math.max(...datos.flatMap((d) => [Number(d.entradas), Number(d.salidas)]), 0);
  const marcas = escala(maximo);
  const tope = marcas.at(-1)!;
  const interior = alto - M.arr - M.aba;
  const cero = M.arr + interior / 2;
  const mitad = interior / 2;
  const banda = (ancho - M.izq - M.der) / Math.max(1, datos.length);
  const grosor = Math.min(24, banda * 0.5);
  const etiquetaCada = Math.max(1, Math.ceil(datos.length / Math.floor((ancho - M.izq) / 56)));

  return (
    <div>
      <Leyenda series={[{ nombre: "Entradas", color: VERDE }, { nombre: "Salidas", color: AZUL }]} />
      <div ref={ref} className="relative mt-2">
        <svg width={ancho} height={alto} role="img" aria-label="Entradas y salidas de caja por semana">
          {[...marcas.slice(1).map((m) => -m).reverse(), ...marcas].map((m) => (
            <g key={m}>
              <line x1={M.izq} x2={ancho - M.der} y1={cero - (m / tope) * mitad} y2={cero - (m / tope) * mitad} stroke={m === 0 ? "#b9b4a5" : REJILLA} />
              {(m === 0 || Math.abs(m) === tope || Math.abs(m) === marcas[2]) && (
                <text x={M.izq - 8} y={cero - (m / tope) * mitad} dy="0.32em" textAnchor="end" fontSize={11} fill={TEXTO}>{dineroCorto(Math.abs(m))}</text>
              )}
            </g>
          ))}
          {datos.map((d, i) => {
            const x = M.izq + i * banda + (banda - grosor) / 2;
            return (
              <g key={d.semana} tabIndex={0} className="outline-none"
                aria-label={`Semana del ${fecha(d.semana)}: entradas ${dinero(d.entradas)}, salidas ${dinero(d.salidas)}`}
                onPointerEnter={() => setActivo(i)} onPointerLeave={() => setActivo(null)} onFocus={() => setActivo(i)} onBlur={() => setActivo(null)}>
                <rect x={M.izq + i * banda} y={M.arr} width={banda} height={interior} fill={activo === i ? "#f6f3ea" : "transparent"} />
                <path d={columna(x, cero - 1, grosor, (Number(d.entradas) / tope) * mitad - 1)} fill={VERDE} />
                <path d={columna(x, cero + 1, grosor, (Number(d.salidas) / tope) * mitad - 1, false)} fill={AZUL} />
                {i % etiquetaCada === 0 && <text x={x + grosor / 2} y={alto - 8} textAnchor="middle" fontSize={11} fill={TEXTO}>{fecha(d.semana).slice(0, 5)}</text>}
              </g>
            );
          })}
        </svg>
        {activo !== null && datos[activo] && (
          <Globo x={M.izq + activo * banda + banda / 2} y={M.arr} ancho={ancho}>
            <p className="mb-1 font-medium text-texto">Semana del {fecha(datos[activo]!.semana)}</p>
            <Fila color={VERDE} nombre="Entradas" valor={dinero(datos[activo]!.entradas)} />
            <Fila color={AZUL} nombre="Salidas" valor={dinero(datos[activo]!.salidas)} />
            <Fila color={TEXTO} nombre="Neto" valor={dinero(Number(datos[activo]!.entradas) - Number(datos[activo]!.salidas))} />
          </Globo>
        )}
      </div>
      <VistaTabla titulo="Flujo semanal de caja" encabezados={["Semana", "Entradas", "Salidas", "Neto"]}
        filas={datos.map((d) => [fecha(d.semana), dinero(d.entradas), dinero(d.salidas), dinero(Number(d.entradas) - Number(d.salidas))])} />
    </div>
  );
}

/** Barras horizontales de un solo tono, de mayor a menor, con la cifra al final. */
export function Barras({ filas, titulo }: { filas: { nombre: string; valor: number; detalle?: string }[]; titulo: string }) {
  const maximo = Math.max(...filas.map((f) => f.valor), 0) || 1;
  return (
    <ul className="space-y-3" aria-label={titulo}>
      {filas.map((f) => (
        <li key={f.nombre} className="grid grid-cols-[8rem_1fr_auto] items-center gap-3 text-sm" title={f.detalle}>
          <span className="truncate text-tenue">{f.nombre}</span>
          <span className="h-3 rounded-r-[4px] bg-[#2e7d4f]" style={{ width: `${Math.max(0.5, (f.valor / maximo) * 100)}%` }} aria-hidden />
          <span className="font-medium tabular-nums">{dinero(f.valor)}</span>
        </li>
      ))}
    </ul>
  );
}
