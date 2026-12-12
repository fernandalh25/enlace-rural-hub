import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, PlusCircle, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Expediente as TExpediente, Movimiento } from "@/api/tipos";
import { NOMBRE_ROL } from "@/api/tipos";
import { useYo } from "@/auth/sesion";
import { Aviso } from "@/components/ui/aviso";
import { Boton } from "@/components/ui/boton";
import { Cargando, ErrorCarga } from "@/components/ui/estados";
import { ListaPestanas, PanelPestana, Pestana, Pestanas } from "@/components/ui/pestanas";
import { Tarjeta } from "@/components/ui/tarjeta";
import { cn } from "@/utils/cn";
import { fecha, iniciales, puntos, saldo } from "@/utils/formato";
import { AvanceHistorico, AvanceSemestre } from "../components/Avances";
import { DialogoAjuste, DialogoRegistro, DialogoReverso } from "../components/Dialogos";
import { TablaActividades } from "../components/TablaActividades";
import { TablaMovimientos } from "../components/TablaMovimientos";
import { catalogosQuery, expedienteQuery } from "../services/consultas";
import { ErrorApi } from "@/api/cliente";

export function Expediente() {
  const { id } = useParams();
  const numero = Number(id);
  if (!Number.isInteger(numero) || numero < 1) return <NoDisponible />;
  return <VistaExpediente id={numero} volver />;
}

export function MiProgreso() {
  const yo = useYo();
  if (!yo.integrante) {
    return (
      <Aviso tono="info" titulo="Esta cuenta no tiene puntos propios">
        La cuenta de administración no corresponde a una persona del voluntariado.
      </Aviso>
    );
  }
  return <VistaExpediente id={yo.integrante.id} propio />;
}

function NoDisponible() {
  return (
    <div className="py-16 text-center">
      <h1 className="text-2xl font-semibold">No encontrado</h1>
      <p className="mt-2 text-tenue">Esta persona no existe o no está dentro de lo que puedes consultar.</p>
      <Link to="/voluntariado/integrantes" className="mt-6 inline-block text-olivo hover:underline">Volver a integrantes</Link>
    </div>
  );
}

function VistaExpediente({ id, volver, propio }: { id: number; volver?: boolean; propio?: boolean }) {
  const consulta = useQuery(expedienteQuery(id));
  const { data: catalogos } = useQuery(catalogosQuery());
  const [dialogo, setDialogo] = useState<"registro" | "ajuste" | null>(null);
  const [aRevertir, setARevertir] = useState<Movimiento | null>(null);

  if (consulta.isPending) return <Cargando />;
  if (consulta.isError) {
    if (consulta.error instanceof ErrorApi && consulta.error.estado === 404) return <NoDisponible />;
    return <ErrorCarga error={consulta.error} reintentar={() => consulta.refetch()} />;
  }
  const e = consulta.data;
  // Solo se registra si la API lo permite y hay un periodo abierto.
  const puedeEditar = e.puede_editar && !!catalogos?.periodo_abierto;

  return (
    <div className="space-y-6">
      {volver && (
        <Link to="/voluntariado/integrantes" className="inline-flex items-center gap-1 text-sm text-olivo hover:underline">
          <ArrowLeft className="size-4" aria-hidden /> Integrantes
        </Link>
      )}
      <Encabezado e={e} propio={propio} />
      {!e.activo && <Aviso tono="aviso">Esta persona está inactiva.</Aviso>}

      {e.saldo ? (
        <div className="grid gap-4 md:grid-cols-3">
          <Cifra titulo="Pendientes al inicio" valor={puntos(e.saldo.puntos_iniciales)} />
          <Cifra titulo="Acumulados en el semestre" valor={puntos(e.saldo.puntos_acumulados)} />
          <SaldoActual valor={e.saldo.puntos_pendientes} />
        </div>
      ) : (
        <Aviso tono="info">No está inscrita en el periodo {e.periodo}.</Aviso>
      )}

      {e.progreso && (
        <div className="grid gap-4 md:grid-cols-2">
          <AvanceHistorico progreso={e.progreso} />
          <AvanceSemestre progreso={e.progreso} />
        </div>
      )}

      {puedeEditar && e.saldo && (
        <div className="flex flex-wrap gap-2">
          <Boton onClick={() => setDialogo("registro")}><PlusCircle className="size-4" aria-hidden /> Registrar movimiento</Boton>
          <Boton variante="secundario" onClick={() => setDialogo("ajuste")}><SlidersHorizontal className="size-4" aria-hidden /> Ajuste</Boton>
        </div>
      )}

      <Tarjeta className="p-6">
        <Pestanas defaultValue="actividades">
          <ListaPestanas aria-label="Detalle del expediente">
            <Pestana value="actividades">Actividades</Pestana>
            <Pestana value="movimientos">Movimientos</Pestana>
            {e.administracion && <Pestana value="administracion">Administración</Pestana>}
          </ListaPestanas>
          <PanelPestana value="actividades"><TablaActividades resumen={e.resumen} /></PanelPestana>
          <PanelPestana value="movimientos">
            <TablaMovimientos integranteId={e.id} puedeEditar={puedeEditar} alRevertir={setARevertir} />
          </PanelPestana>
          {e.administracion && (
            <PanelPestana value="administracion"><Administracion datos={e.administracion} /></PanelPestana>
          )}
        </Pestanas>
      </Tarjeta>

      {puedeEditar && (
        <>
          <DialogoRegistro abierto={dialogo === "registro"} alCambiar={(a) => setDialogo(a ? "registro" : null)} integrante={e} />
          <DialogoAjuste abierto={dialogo === "ajuste"} alCambiar={(a) => setDialogo(a ? "ajuste" : null)} integrante={e} />
          <DialogoReverso movimiento={aRevertir} alCerrar={() => setARevertir(null)} />
        </>
      )}
    </div>
  );
}

function Encabezado({ e, propio }: { e: TExpediente; propio?: boolean }) {
  const datos = [e.comunidad.nombre, e.microproyecto?.codigo, e.rol ? NOMBRE_ROL[e.rol.codigo] : null, `Periodo ${e.periodo}`].filter(Boolean);
  return (
    <section className="flex items-center gap-5 rounded-2xl bg-destacado px-6 py-5">
      <span className="grid size-14 shrink-0 place-items-center rounded-full bg-bosque font-titulo text-lg font-semibold text-crema" aria-hidden>
        {iniciales(e.nombre)}
      </span>
      <div>
        {propio && <p className="text-xs font-medium tracking-widest text-olivo uppercase">Mi progreso</p>}
        <h1 className="text-2xl font-semibold">{e.nombre}</h1>
        <p className="mt-1 text-sm text-tenue">{datos.join(" · ")}</p>
      </div>
    </section>
  );
}

function Cifra({ titulo, valor }: { titulo: string; valor: string }) {
  return (
    <Tarjeta className="px-6 py-5">
      <p className="text-sm text-tenue">{titulo}</p>
      <p className="mt-1 font-titulo text-3xl font-semibold text-bosque tabular-nums">{valor}</p>
    </Tarjeta>
  );
}

function SaldoActual({ valor }: { valor: number }) {
  const { estado } = saldo(valor);
  const texto = estado === "favor" ? puntos(-valor) : puntos(valor);
  const leyenda = estado === "favor" ? "Puntos a favor" : estado === "cero" ? "Sin puntos pendientes" : "Puntos pendientes actuales";
  return (
    <div className="rounded-tarjeta bg-bosque px-6 py-5 text-crema shadow-suave">
      <p className="text-sm text-crema/80">{leyenda}</p>
      <p className={cn("mt-1 font-titulo text-3xl font-semibold tabular-nums")}>
        {texto}
        {estado === "favor" && <span className="ml-2 text-base font-medium">a favor</span>}
      </p>
    </div>
  );
}

function Administracion({ datos }: { datos: NonNullable<TExpediente["administracion"]> }) {
  return (
    <div className="grid gap-6 md:grid-cols-3">
      <div>
        <h3 className="mb-2 font-semibold">Cuenta</h3>
        {datos.cuenta ? (
          <dl className="space-y-1 text-sm">
            <dt className="text-tenue">Correo</dt><dd className="break-all">{datos.cuenta.email}</dd>
            <dt className="text-tenue">Estado</dt>
            <dd>{datos.cuenta.activo ? "Activa" : "Desactivada"}{datos.cuenta.debe_cambiar_password && " · contraseña temporal"}</dd>
          </dl>
        ) : (
          <p className="text-sm text-tenue">Sin cuenta.</p>
        )}
      </div>
      <Historial titulo="Roles" filas={datos.historial_roles.map((r) => ({ texto: NOMBRE_ROL[r.codigo], desde: r.desde, hasta: r.hasta }))} />
      <Historial titulo="Microproyectos" filas={datos.historial_microproyectos.map((m) => ({ texto: m.codigo, desde: m.desde, hasta: m.hasta }))} />
    </div>
  );
}

function Historial({ titulo, filas }: { titulo: string; filas: { texto: string; desde: string; hasta: string | null }[] }) {
  return (
    <div>
      <h3 className="mb-2 font-semibold">{titulo}</h3>
      <ul className="space-y-1 text-sm">
        {filas.map((f, i) => (
          <li key={i}>
            <span className="font-medium">{f.texto}</span>{" "}
            <span className="text-tenue">desde {fecha(f.desde)}{f.hasta ? ` hasta ${fecha(f.hasta)}` : " (actual)"}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
