import { Link } from "react-router-dom";

export function NoEncontrado() {
  return (
    <div className="py-16 text-center">
      <h1 className="text-2xl font-semibold">No encontrado</h1>
      <p className="mt-2 text-tenue">La página que buscas no existe o no tienes acceso a ella.</p>
      <Link to="/" className="mt-6 inline-block text-olivo hover:underline">
        Volver al inicio
      </Link>
    </div>
  );
}
