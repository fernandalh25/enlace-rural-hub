import { useLocation, useNavigate } from "react-router-dom";

/** La pestaña activa vive en el #hash: un enlace puede abrir una pestaña concreta. */
export function usePestana(defecto: string): [string, (p: string) => void] {
  const { hash, pathname, search } = useLocation();
  const navegar = useNavigate();
  const actual = hash.slice(1) || defecto;
  return [actual, (p) => navegar({ pathname, search, hash: p === defecto ? "" : p }, { replace: true })];
}
