import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Lock } from "lucide-react";
import { Link, Navigate } from "react-router-dom";
import type { ModuloAcceso } from "@/api/tipos";
import { useYo } from "@/auth/sesion";
import { PaisajeBienvenida } from "@/components/ilustraciones";
import { Insignia } from "@/components/ui/insignia";
import { MODULOS_FRONTEND } from "@/modules/registry";
import { catalogosQuery } from "@/modules/voluntariado/services/consultas";
import { cn } from "@/utils/cn";

/** Portal de módulos. Si el rol tiene un solo módulo, entra directo a él. */
export function Portal() {
  const yo = useYo();
  const { data: catalogos } = useQuery(catalogosQuery());

  if (yo.modulo_inicial) {
    const ruta = MODULOS_FRONTEND[yo.modulo_inicial]?.ruta;
    if (ruta) return <Navigate to={ruta} replace />;
  }

  return (
    <div className="space-y-8">
      <section className="flex items-center justify-between gap-6 rounded-2xl bg-destacado px-8 py-7">
        <div>
          <p className="text-xs font-medium tracking-widest text-olivo uppercase">Nuestra comunidad</p>
          <h1 className="mt-2 text-3xl font-semibold">¡Qué gusto tenerte aquí!</h1>
          <p className="mt-2 text-tenue">Conectamos personas, comunidades y proyectos.</p>
          {catalogos?.periodo_abierto && (
            <p className="mt-3 text-sm text-olivo">Periodo {catalogos.periodo_abierto}</p>
          )}
        </div>
        <PaisajeBienvenida className="hidden h-24 w-40 shrink-0 sm:block" />
      </section>

      <section>
        <h2 className="mb-4 text-xl font-semibold">Explora nuestros módulos</h2>
        <ul className="grid gap-4 sm:grid-cols-2">
          {yo.modulos.map((m) => (
            <li key={m.codigo}>
              <TarjetaModulo modulo={m} />
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function TarjetaModulo({ modulo }: { modulo: ModuloAcceso }) {
  const local = MODULOS_FRONTEND[modulo.codigo];
  const Icono = local?.icono;
  const activo = modulo.disponible && modulo.acceso !== null && local?.ruta;
  const contenido = (
    <>
      <div className="flex items-start justify-between">
        {Icono && <Icono className={cn("size-6", activo ? "text-salvia" : "text-olivo")} aria-hidden />}
        {activo && <ArrowUpRight className="size-5 opacity-70" aria-hidden />}
      </div>
      <h3 className={cn("mt-4 text-lg font-semibold", activo && "text-crema")}>{modulo.nombre}</h3>
      <p className={cn("mt-1 text-sm", activo ? "text-crema/80" : "text-tenue")}>{modulo.descripcion}</p>
      <div className="mt-4">
        {!modulo.disponible ? (
          <Insignia tono="neutro">Próximamente</Insignia>
        ) : !modulo.acceso ? (
          <Insignia tono="neutro">
            <Lock className="size-3" aria-hidden /> Sin acceso
          </Insignia>
        ) : (
          <Insignia className="bg-olivo/40 text-crema">Disponible</Insignia>
        )}
      </div>
    </>
  );
  const base = "block h-full rounded-tarjeta p-6 shadow-suave";
  if (activo) {
    return (
      <Link to={local.ruta!} className={cn(base, "bg-bosque text-crema transition-colors hover:bg-bosque-oscuro")}>
        {contenido}
      </Link>
    );
  }
  return (
    <div className={cn(base, "border border-borde/70 bg-superficie")} aria-disabled>
      {contenido}
    </div>
  );
}
