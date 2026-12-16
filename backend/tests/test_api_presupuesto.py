"""API de Presupuesto, etapa 7, con datos ficticios (el mundo de tests/test_api.py).

Planeación de prueba (cifras sintéticas): cuota de 2401 en 4 parcialidades; tarifas y plan
de 4 simples y 3 dobles de 13 plazas por comunidad (transporte proyectado: 137,000); un gasto
operativo de 6 × 1000. Los 8 integrantes del mundo están activos: cuotas esperadas 8 × 2401.
"""

import re
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.main import app
from app.models import (
    Actividad,
    Auditoria,
    Comunidad,
    ComunidadMicroproyecto,
    Fondo,
    FondoPeriodo,
    Gasto,
    GastoOperativoConfig,
    Ingreso,
    LoteMovimientos,
    MovimientoCaja,
    MovimientoPuntos,
    Pago,
    Periodo,
    PlanTransporte,
    PresupuestoSemestral,
    RevisionPresupuesto,
    TarifaTransporte,
    VencimientoCuota,
)
from app.preparar_demo import crear_supuesto_recursos
from tests.test_api import client, como, login, lote, mundo  # noqa: F401

API = "/api/presupuesto"
FECHAS = [date(2026, 8, 31), date(2026, 9, 21), date(2026, 10, 12), date(2026, 11, 2)]
TARIFAS = {
    "Huehuetlilla": ("5500", "9000"),
    "Plomosas": ("5000", "8000"),
    "Saucillo": ("5000", "8000"),
}
SABADO = date(2026, 9, 12)
DOMINGO = date(2026, 9, 13)
CUOTAS_ESPERADAS = 8 * 2401


@pytest.fixture
def planeacion(session: Session, o26: Periodo, mundo) -> dict[str, int]:
    comunidades = dict(session.execute(select(Comunidad.nombre, Comunidad.id)).all())
    session.add(
        PresupuestoSemestral(
            periodo_id=o26.id, cuota_total=Decimal("2401"), num_parcialidades=4,
            cupo_minimo=6, capacidad_habitual=13,
        )
    )  # fmt: skip
    session.flush()
    for numero, (fecha, monto) in enumerate(zip(FECHAS, ("600", "600", "600", "601")), 1):
        session.add(VencimientoCuota(periodo_id=o26.id, numero=numero, fecha_limite=fecha,
                                     monto=Decimal(monto)))
    for nombre, (simple, doble) in TARIFAS.items():
        for tipo, monto, cantidad in (("SIMPLE", simple, 4), ("DOBLE", doble, 3)):
            datos = {"periodo_id": o26.id, "comunidad_id": comunidades[nombre],
                     "tipo_brigada": tipo, "plazas": 13}
            session.add(TarifaTransporte(**datos, monto=Decimal(monto), incluye_iva=True))
            session.add(PlanTransporte(**datos, cantidad=cantidad))
    session.add(
        GastoOperativoConfig(
            periodo_id=o26.id, codigo="SERVIDOR", concepto="Servidor", periodicidad="MENSUAL",
            costo_unitario=Decimal("1000"), cantidad_semestre=Decimal("6"),
        )
    )  # fmt: skip
    session.commit()
    return comunidades


def _fondos(session: Session, periodo_id: int) -> int:
    """Un fondo general por comunidad y uno por cada microproyecto activo, de 1000 cada uno."""
    combinaciones = [(c, None) for c in session.scalars(select(Comunidad.id))] + list(
        session.execute(
            select(ComunidadMicroproyecto.comunidad_id, ComunidadMicroproyecto.microproyecto_id)
            .where(ComunidadMicroproyecto.activo)
        )
    )
    for comunidad_id, mp_id in combinaciones:
        fondo = Fondo(comunidad_id=comunidad_id, microproyecto_id=mp_id,
                      tipo="GENERAL" if mp_id is None else "MICROPROYECTO")
        session.add(fondo)
        session.flush()
        session.add(FondoPeriodo(fondo_id=fondo.id, periodo_id=periodo_id,
                                 asignacion_nueva=Decimal("1000")))
    session.commit()
    return 1000 * len(combinaciones)


def _clave() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def salida(comunidad_id: int, fecha: date, tipo: str = "SIMPLE", plazas: int = 13) -> dict:
    regreso = fecha + timedelta(days=1) if tipo == "DOBLE" else fecha
    return {"comunidad_id": comunidad_id, "tipo_brigada": tipo, "plazas": plazas,
            "fecha_salida": fecha.isoformat(), "fecha_regreso": regreso.isoformat()}


def programar(client, como, *salidas, nombre="Brigada ficticia", headers=None):
    return client.post(
        f"{API}/brigadas",
        json={"periodo": "O26", "nombre": nombre, "salidas": list(salidas)},
        headers={**como("mesa"), **(headers or _clave())},
    )


def _por_comunidad(brigada: dict) -> dict[str, dict]:
    return {s["comunidad"]: s for s in brigada["salidas"]}


def _accion(client, como, salida_id: int, accion: str, **cuerpo):
    return client.post(f"{API}/salidas/{salida_id}/{accion}", json=cuerpo, headers=como("mesa"))


def _proyeccion(client, como) -> dict:
    respuesta = client.get(f"{API}/semestres/O26/proyeccion", headers=como("mesa"))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def _version(client, como) -> int:
    return client.get(f"{API}/semestres/O26", headers=como("mesa")).json()["version"]


# ------------------------------------------------------------------ Permisos


def _url(ruta: str) -> str:
    valores = {"periodo": "O26", "tipo": "SIMPLE", "codigo": "X", "plazas": "13"}
    return re.sub(r"\{(\w+)\}", lambda m: valores.get(m.group(1), "1"), ruta)


def _rutas(prefijo: str) -> list[tuple[str, str]]:
    """Todas las operaciones publicadas en OpenAPI bajo el prefijo."""
    return [
        (metodo.upper(), ruta)
        for ruta, operaciones in app.openapi()["paths"].items()
        if ruta.startswith(prefijo)
        for metodo in operaciones
    ]


def test_presupuesto_es_solo_para_mesa(client, como, mundo):
    rutas = _rutas(API)
    assert len(rutas) >= 25
    for metodo, ruta in rutas:
        url = _url(ruta)
        assert client.request(metodo, url).status_code == 401, (metodo, ruta)
        for alias in ("coord", "coord_com", "coord_fap", "vol_pf"):
            respuesta = client.request(metodo, url, headers=como(alias))
            assert respuesta.status_code == 403, (metodo, ruta, alias)


def test_ninguna_ruta_de_la_api_es_publica_salvo_login_y_salud(client):
    publicas = {("POST", "/api/auth/login"), ("GET", "/api/salud")}
    rutas = _rutas("/api")
    assert len(rutas) >= 40 and publicas <= set(rutas)
    for metodo, ruta in rutas:
        if (metodo, ruta) in publicas:
            continue
        assert client.request(metodo, _url(ruta)).status_code == 401, (metodo, ruta)


# ------------------------------------------------------------------ Semestre


def test_detalle_con_dinero_como_texto(client, como, planeacion):
    detalle = client.get(f"{API}/semestres/O26", headers=como("mesa")).json()
    assert detalle["cuota_total"] == "2401.00"
    assert [p["monto"] for p in detalle["parcialidades"]] == ["600.00", "600.00", "600.00", "601.00"]
    assert detalle["apertura_caja"] is None  # por confirmar, no cero
    assert detalle["es_demo"] is False
    resumen = client.get(f"{API}/semestres", headers=como("mesa")).json()
    assert resumen == [{"periodo": "O26", "estado": "BORRADOR", "estado_financiero": "ABIERTO",
                        "estado_periodo": "ABIERTO", "cuota_total": "2401.00", "version": 1}]


def test_cupo_minimo_configurable_con_version(client, como, planeacion, session):
    url = f"{API}/semestres/O26"
    viejo = client.patch(url, json={"version": 9, "cupo_minimo": 5}, headers=como("mesa"))
    assert viejo.status_code == 409
    nuevo = client.patch(url, json={"version": 1, "cupo_minimo": 5}, headers=como("mesa"))
    assert nuevo.status_code == 200, nuevo.text
    assert (nuevo.json()["semestre"]["cupo_minimo"], nuevo.json()["semestre"]["version"]) == (5, 2)
    assert client.patch(url, json={"version": 2, "cupo_minimo": 20},
                        headers=como("mesa")).status_code == 422  # mayor que la capacidad
    assert client.patch(url, json={"version": 2, "estado": "APROBADO"},
                        headers=como("mesa")).status_code == 422  # campo desconocido
    assert session.scalar(
        select(func.count()).select_from(Auditoria).where(Auditoria.accion == "ACTUALIZAR_SEMESTRE")
    ) == 1


def test_cuota_con_otro_numero_de_parcialidades(client, como, planeacion, session, o26):
    cuerpo = {
        "version": 1, "cuota_total": "2401.00",
        "parcialidades": [{"fecha_limite": "2026-09-01", "monto": "800"},
                          {"fecha_limite": "2026-10-01", "monto": "800"},
                          {"fecha_limite": "2026-11-01", "monto": 801}],
    }  # fmt: skip
    respuesta = client.put(f"{API}/semestres/O26/cuota", json=cuerpo, headers=como("mesa"))
    assert respuesta.status_code == 200, respuesta.text
    datos = respuesta.json()
    assert datos["parcialidades_cambiadas"] == 4  # tres nuevas y la cuarta sin sustituta
    assert datos["revision"] is None  # en borrador no es revisión
    assert [p["monto"] for p in datos["semestre"]["parcialidades"]] == ["800.00", "800.00", "801.00"]
    assert session.scalar(select(func.count()).select_from(VencimientoCuota)) == 7
    # La misma versión ya no sirve.
    assert client.put(f"{API}/semestres/O26/cuota", json=cuerpo,
                      headers=como("mesa")).status_code == 409
    cuerpo |= {"version": 2, "cuota_total": "2000.00"}
    respuesta = client.put(f"{API}/semestres/O26/cuota", json=cuerpo, headers=como("mesa"))
    assert respuesta.status_code == 422 and "suman" in respuesta.json()["detalle"]
    cuerpo |= {"cuota_total": "2401.001"}
    assert client.put(f"{API}/semestres/O26/cuota", json=cuerpo,
                      headers=como("mesa")).status_code == 422  # más de dos decimales


# ----------------------------------------------- Aprobación y revisiones


def test_aprobacion_guarda_linea_base_y_las_revisiones_piden_motivo(
    client, como, planeacion, session, o26
):
    aprobar = f"{API}/semestres/O26/aprobacion"
    faltan = client.post(aprobar, json={"version": 1}, headers=como("mesa"))
    assert faltan.status_code == 422
    assert any("fondo general" in e["detalle"] for e in faltan.json()["errores"])
    fondos = _fondos(session, o26.id)

    aprobado = client.post(aprobar, json={"version": 1}, headers=como("mesa"))
    assert aprobado.status_code == 200, aprobado.text
    revision = aprobado.json()["revision"]
    assert (revision["numero"], revision["tipo"]) == (1, "APROBACION")
    egresos = 137000 + 6000 + fondos
    assert revision["linea_base"]["cifras"]["egresos_total"] == f"{egresos}.00"
    version = aprobado.json()["semestre"]["version"]
    assert client.post(aprobar, json={"version": version},
                       headers=como("mesa")).status_code == 409  # ya está aprobado

    # Cambiar una tarifa ya es una revisión extraordinaria: exige motivo.
    tarifa = f"{API}/semestres/O26/tarifas/{planeacion['Plomosas']}/SIMPLE/13"
    sin_motivo = client.put(tarifa, json={"version": 1, "monto": "5300", "incluye_iva": True},
                            headers=como("mesa"))
    assert sin_motivo.status_code == 422 and "motivo" in sin_motivo.json()["detalle"]
    con_motivo = client.put(
        tarifa, json={"version": 1, "monto": "5300", "incluye_iva": True, "motivo": "Cotización"},
        headers=como("mesa"),
    )
    assert con_motivo.status_code == 200, con_motivo.text
    assert (con_motivo.json()["revision"]["numero"], con_motivo.json()["revision"]["tipo"]) == (
        2, "REVISION",
    )  # fmt: skip

    # La cuota también se revisa con motivo; las versiones anteriores se conservan.
    version = _version(client, como)
    cuota = {"version": version, "cuota_total": "2300", "motivo": "Ajuste extraordinario",
             "parcialidades": [{"fecha_limite": f.isoformat(), "monto": "575"} for f in FECHAS]}
    respuesta = client.put(f"{API}/semestres/O26/cuota", json=cuota, headers=como("mesa"))
    assert respuesta.status_code == 200, respuesta.text
    revisiones = client.get(f"{API}/semestres/O26/revisiones", headers=como("mesa")).json()
    assert [(r["numero"], r["tipo"]) for r in revisiones] == [
        (1, "APROBACION"), (2, "REVISION"), (3, "REVISION"),
    ]  # fmt: skip
    assert revisiones[0]["linea_base"]["cuota_total"] == "2401.00"
    assert revisiones[2]["linea_base"]["cuota_total"] == "2300.00"

    # La proyección compara contra la última línea base.
    base = _proyeccion(client, como)["linea_base"]
    assert base["revision"] == 3
    assert base["cifras"]["egresos_total"]["diferencia"] == "0.00"


# ------------------------------------------------------------------ Proyección


def test_proyeccion_separa_proyectado_recibido_y_caja(client, como, planeacion, session, o26):
    p = _proyeccion(client, como)
    assert p["ingresos_proyectados"]["cuotas"]["proyectado"] == f"{CUOTAS_ESPERADAS}.00"
    assert p["ingresos_proyectados"]["supuestos"] == []
    assert p["ingresos_recibidos"]["total"] == "0.00"
    transporte = p["egresos_proyectados"]["transporte"]
    assert transporte["proyectado"] == "137000.00"
    assert p["egresos_proyectados"]["gastos_operativos"] == "6000.00"
    assert p["egresos_proyectados"]["total"] == "143000.00"
    assert p["resultado_proyectado"] == f"{CUOTAS_ESPERADAS - 143000}.00"
    assert p["caja"] == {"estado": "POR_CONFIRMAR", "apertura": None, "entradas": "0.00",
                         "salidas": "0.00", "movimientos_netos": "0.00", "disponible": None}
    assert p["linea_base"] is None


def test_supuestos_solo_en_la_demo_y_sin_dinero(client, como, planeacion, session, o26):
    url = f"{API}/semestres/O26/supuestos/RECURSOS_COMPLEMENTARIOS"
    fuera = client.patch(url, json={"version": 1, "monto": "0"}, headers=como("mesa"))
    assert fuera.status_code == 422 and "demo" in fuera.json()["detalle"]

    session.execute(text("SELECT set_config('enlace.entorno', 'demo', true)"))
    crear_supuesto_recursos(session, "O26", Decimal("150000"))
    session.commit()
    p = _proyeccion(client, como)
    supuesto = p["ingresos_proyectados"]["supuestos"][0]
    assert (supuesto["monto"], supuesto["simulado"]) == ("150000.00", True)
    assert p["ingresos_proyectados"]["total"] == f"{CUOTAS_ESPERADAS + 150000}.00"
    assert any("simulados" in a for a in p["advertencias"])
    assert p["ingresos_recibidos"]["total"] == "0.00"
    assert p["caja"]["apertura"] is None

    cambio = client.patch(url, json={"version": 1, "activo": False}, headers=como("mesa"))
    assert cambio.status_code == 200, cambio.text
    assert _proyeccion(client, como)["ingresos_proyectados"]["total"] == f"{CUOTAS_ESPERADAS}.00"
    for modelo in (Ingreso, Pago, MovimientoCaja, Gasto):
        assert session.scalar(select(func.count()).select_from(modelo)) == 0


# ------------------------------------------------------------------ Brigadas


def test_programar_valida_y_advierte(client, como, planeacion):
    c = planeacion
    errores = programar(client, como, salida(c["Plomosas"], SABADO),
                        salida(c["Plomosas"], DOMINGO))
    assert errores.status_code == 422
    assert "dos veces" in errores.json()["errores"][0]["detalle"]
    doble_mal = programar(client, como, {**salida(c["Saucillo"], SABADO, "DOBLE"),
                                         "fecha_regreso": SABADO.isoformat()})
    assert doble_mal.status_code == 422
    sin_tarifa = programar(client, como, salida(c["Saucillo"], DOMINGO, plazas=16))
    assert "no tiene tarifa vigente" in sin_tarifa.json()["errores"][0]["detalle"]

    bien = programar(client, como, salida(c["Saucillo"], SABADO))
    assert bien.status_code == 201, bien.text
    assert any("lo habitual es domingo" in a for a in bien.json()["advertencias"])
    assert bien.json()["salidas"][0]["costo_previsto"] == "5000.00"


def test_programar_es_idempotente(client, como, planeacion, session):
    clave = _clave()
    cuerpo = salida(planeacion["Plomosas"], SABADO)
    primera = programar(client, como, cuerpo, headers=clave)
    repetida = programar(client, como, cuerpo, headers=clave)
    assert (primera.status_code, repetida.status_code) == (201, 201)
    assert primera.json() == repetida.json()
    otra = programar(client, como, cuerpo, nombre="Otra", headers=clave)
    assert otra.status_code == 409
    assert session.scalar(select(func.count()).select_from(Actividad)) == 1
    sin_clave = client.post(f"{API}/brigadas", json={"periodo": "O26", "nombre": "x",
                                                     "salidas": [cuerpo]}, headers=como("mesa"))
    assert sin_clave.status_code == 422


def test_cupo_minimo_exige_excepcion_y_nunca_cancela_solo(client, como, planeacion, session):
    brigada = programar(client, como, salida(planeacion["Plomosas"], SABADO)).json()
    s = brigada["salidas"][0]
    puntos_antes = session.scalar(select(func.count()).select_from(MovimientoPuntos))
    pocos = _accion(client, como, s["id"], "realizacion", version=s["version"], participantes=4)
    assert pocos.status_code == 422
    assert "excepción" in pocos.json()["detalle"]
    sigue = client.get(f"{API}/brigadas/{brigada['id']}", headers=como("mesa")).json()
    assert sigue["salidas"][0]["estado"] == "PROGRAMADA"

    hecha = _accion(client, como, s["id"], "realizacion", version=s["version"], participantes=4,
                    excepcion_motivo="La comunidad lo pidió")
    assert hecha.status_code == 200, hecha.text
    final = hecha.json()
    assert final["estado"] == "REALIZADA"
    assert final["salidas"][0]["excepcion_cupo_motivo"] == "La comunidad lo pidió"
    assert final["salidas"][0]["costo_real"] == "5000.00"
    # Realizar no registra puntos: se registran en Voluntariado.
    assert session.scalar(select(func.count()).select_from(MovimientoPuntos)) == puntos_antes
    assert any("4 participantes y 0 personas con puntos" in a for a in final["advertencias"])
    repetir = _accion(client, como, s["id"], "realizacion", version=final["salidas"][0]["version"],
                      participantes=9)
    assert repetir.status_code == 409


def test_cancelar_todas_cancela_la_brigada(client, como, planeacion):
    c = planeacion
    brigada = programar(client, como, salida(c["Plomosas"], SABADO),
                        salida(c["Huehuetlilla"], SABADO)).json()
    for s in brigada["salidas"]:
        sin_motivo = _accion(client, como, s["id"], "cancelacion", version=s["version"], motivo="")
        assert sin_motivo.status_code == 422
        r = _accion(client, como, s["id"], "cancelacion", version=s["version"],
                    motivo="Pocos confirmados")
        assert r.status_code == 200, r.text
    assert (r.json()["estado"], r.json()["motivo_cancelacion"]) == (
        "CANCELADA", "Se cancelaron todas sus salidas",
    )  # fmt: skip


def test_tarifa_nueva_respeta_precio_confirmado_y_realizadas(client, como, planeacion):
    plomosas = planeacion["Plomosas"]
    s1, s2, s3 = (
        programar(client, como, salida(plomosas, SABADO + timedelta(weeks=n))).json()["salidas"][0]
        for n in range(3)
    )
    confirmada = _accion(client, como, s1["id"], "precio", version=s1["version"])
    assert confirmada.json()["salidas"][0]["precio_confirmado"] is True
    realizada = _accion(client, como, s2["id"], "realizacion", version=s2["version"],
                        participantes=10)
    assert realizada.status_code == 200

    tarifa = client.put(f"{API}/semestres/O26/tarifas/{plomosas}/SIMPLE/13",
                        json={"version": 1, "monto": "5300", "incluye_iva": True},
                        headers=como("mesa"))
    assert tarifa.status_code == 200, tarifa.text
    datos = tarifa.json()
    assert (datos["tarifa"]["monto"], datos["tarifa"]["version"]) == ("5300.00", 2)
    assert datos["salidas_actualizadas"] == [s3["id"]]
    assert datos["salidas_con_precio_confirmado"] == [s1["id"]]
    costos = {
        s["id"]: (s["costo_previsto"], s["costo_real"])
        for b in client.get(f"{API}/semestres/O26/brigadas", headers=como("mesa")).json()
        for s in b["salidas"]
    }
    assert costos == {s1["id"]: ("5000.00", None), s2["id"]: ("5000.00", "5000.00"),
                      s3["id"]: ("5300.00", None)}
    historial = client.get(f"{API}/semestres/O26/tarifas?historial=true", headers=como("mesa"))
    assert len(historial.json()) == 7

    # Cambiar un precio confirmado es explícito y con motivo.
    s1 = _por_comunidad(confirmada.json())["Plomosas"]
    sin_motivo = _accion(client, como, s1["id"], "precio", version=s1["version"], costo="5300")
    assert sin_motivo.status_code == 422
    con_motivo = _accion(client, como, s1["id"], "precio", version=s1["version"], costo="5300",
                         motivo="El proveedor aceptó la tarifa nueva")
    assert con_motivo.json()["salidas"][0]["costo_previsto"] == "5300.00"

    linea = next(x for x in client.get(f"{API}/semestres/O26/plan", headers=como("mesa")).json()
                 if (x["comunidad_id"], x["tipo_brigada"]) == (plomosas, "SIMPLE"))
    # Realizada 5000 + programadas 5300 + 5300 + una por programar a 5300.
    assert (linea["realizadas"], linea["programadas"], linea["por_programar"]) == (1, 2, 1)
    assert linea["costo_proyectado"] == "20900.00"


def test_plan_advierte_si_queda_debajo_de_lo_programado(client, como, planeacion):
    plomosas = planeacion["Plomosas"]
    programar(client, como, salida(plomosas, SABADO))
    url = f"{API}/semestres/O26/plan/{plomosas}/SIMPLE/13"
    respuesta = client.put(url, json={"version": 1, "cantidad": 0}, headers=como("mesa"))
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["advertencias"]
    assert respuesta.json()["linea"]["costo_proyectado"] == "5000.00"
    nueva = client.put(f"{API}/semestres/O26/plan/{plomosas}/SIMPLE/16",
                       json={"cantidad": 1}, headers=como("mesa"))
    assert nueva.status_code == 422  # sin tarifa de 16 plazas


# ---------------------------------------------------- De punta a punta


def test_flujo_completo(client, como, planeacion, session, o26):
    c = planeacion
    brigada = programar(client, como, salida(c["Plomosas"], SABADO),
                        salida(c["Huehuetlilla"], SABADO), salida(c["Saucillo"], DOMINGO))
    assert brigada.status_code == 201, brigada.text
    s = _por_comunidad(brigada.json())

    cancelada = _accion(client, como, s["Saucillo"]["id"], "cancelacion",
                        version=s["Saucillo"]["version"], motivo="Solo 3 confirmados")
    assert cancelada.json()["estado"] == "PROGRAMADA"  # las otras siguen
    _accion(client, como, s["Plomosas"]["id"], "realizacion",
            version=s["Plomosas"]["version"], participantes=9)
    final = _accion(client, como, s["Huehuetlilla"]["id"], "realizacion",
                    version=s["Huehuetlilla"]["version"], participantes=8, costo_real="5570")
    assert final.json()["estado"] == "REALIZADA"

    pendientes = client.get(f"{API}/semestres/O26/transporte/por-pagar", headers=como("mesa"))
    semanas = pendientes.json()
    assert [(w["semana"], w["total"]) for w in semanas] == [("2026-09-07", "10570.00")]
    ids = [x["id"] for x in semanas[0]["salidas"]]

    clave = _clave()
    cuerpo = {"fecha": "2026-09-14", "salida_ids": ids, "proveedor": "Transportes ficticios",
              "referencia": "Transferencia 1"}
    pago = client.post(f"{API}/transporte/pagos", json=cuerpo, headers={**como("mesa"), **clave})
    assert pago.status_code == 201, pago.text
    assert (pago.json()["monto"], pago.json()["comprobacion"]) == ("10570.00", "PENDIENTE")
    repetido = client.post(f"{API}/transporte/pagos", json=cuerpo,
                           headers={**como("mesa"), **clave})
    assert repetido.json() == pago.json()
    otro = client.post(f"{API}/transporte/pagos", json=cuerpo, headers={**como("mesa"), **_clave()})
    assert otro.status_code == 422
    assert all("Ya tiene un pago" in e["detalle"] for e in otro.json()["errores"])
    assert session.scalar(select(func.count()).select_from(Gasto)) == 1
    movimiento = session.scalars(select(MovimientoCaja)).one()
    assert (movimiento.tipo, movimiento.cuenta, movimiento.monto) == (
        "EGRESO", "CENTRAL", Decimal("10570"),
    )  # fmt: skip
    assert client.get(f"{API}/semestres/O26/transporte/por-pagar",
                      headers=como("mesa")).json() == []

    p = _proyeccion(client, como)
    transporte = p["egresos_proyectados"]["transporte"]
    # Huehuetlilla costó 70 más; la salida cancelada de Saucillo ya no cuesta.
    assert transporte["proyectado"] == f"{137000 + 70 - 5000}.00"
    assert (transporte["realizado"], transporte["pagado"]) == ("10570.00", "10570.00")
    assert transporte["salidas_canceladas"] == 1
    assert p["caja"]["salidas"] == "10570.00"
    assert p["caja"]["movimientos_netos"] == "-10570.00"
    assert p["caja"]["disponible"] is None  # sin apertura confirmada


# ---------------------------------------------------- Cierre financiero


def test_cierre_financiero(client, como, planeacion, session, o26):
    cerrar = f"{API}/semestres/O26/cierre-financiero"
    sin_aprobar = client.post(cerrar, json={"version": 1, "motivo": "Fin"}, headers=como("mesa"))
    assert sin_aprobar.status_code == 422
    _fondos(session, o26.id)
    client.post(f"{API}/semestres/O26/aprobacion", json={"version": 1}, headers=como("mesa"))
    brigada = programar(client, como, salida(planeacion["Plomosas"], SABADO)).json()

    pendiente = client.post(cerrar, json={"version": _version(client, como), "motivo": "Fin"},
                            headers=como("mesa"))
    assert pendiente.status_code == 422
    assert "programadas" in pendiente.json()["errores"][0]["detalle"]
    s = brigada["salidas"][0]
    _accion(client, como, s["id"], "cancelacion", version=s["version"], motivo="Lluvia")

    cerrado = client.post(cerrar, json={"version": _version(client, como), "motivo": "Fin"},
                          headers=como("mesa"))
    assert cerrado.status_code == 200, cerrado.text
    assert cerrado.json()["semestre"]["estado_financiero"] == "CERRADO"
    assert cerrado.json()["revision"]["tipo"] == "CIERRE"
    assert session.scalar(select(Periodo.estado).where(Periodo.id == o26.id)) == "ABIERTO"
    despues = client.patch(f"{API}/semestres/O26",
                           json={"version": _version(client, como), "cupo_minimo": 5},
                           headers=como("mesa"))
    assert despues.status_code == 422
    assert session.scalar(select(func.count()).select_from(RevisionPresupuesto)) == 2


# ---------------------------------------------------- Lotes de puntos ligados


def test_lote_ligado_a_la_brigada(client, como, mundo, planeacion, session):
    brigada = programar(client, como, salida(planeacion["Plomosas"], SABADO)).json()
    actividad = {"actividad_id": brigada["id"]}
    url = "/api/movimientos"
    bien = client.post(url, json=lote(mundo, ("vol_pf", "BRIGADA_SIMPLE", 1),
                                      ("vol_pd", "BRIGADA_SIMPLE", 1), **actividad),
                       headers=como("mesa"))
    assert bien.status_code == 201, bien.text
    assert session.scalar(select(LoteMovimientos.actividad_id)) == brigada["id"]

    otra_vez = client.post(url, json=lote(mundo, ("vol_pf", "BRIGADA_SIMPLE", 1), **actividad),
                           headers=como("mesa"))
    assert otra_vez.status_code == 422
    assert "ya tiene registro" in otra_vez.json()["errores"][0]["detalle"]
    tipo_mal = client.post(url, json=lote(mundo, ("vol_pf2", "EVENTO_RECAUDACION", 1),
                                          **actividad), headers=como("mesa"))
    assert "no corresponde" in tipo_mal.json()["errores"][0]["detalle"]
    fecha_mal = client.post(url, json=lote(mundo, ("vol_pf2", "BRIGADA_SIMPLE", 1),
                                           fecha_actividad="2026-09-19", **actividad),
                            headers=como("mesa"))
    assert fecha_mal.status_code == 422
    ajuste = client.post(url, json=lote(mundo, ("vol_pf2", "AJUSTE_PUNTOS", 1), clase="AJUSTE",
                                        motivo="Prueba", **actividad), headers=como("mesa"))
    assert ajuste.status_code == 422 and "ajuste" in ajuste.json()["detalle"]

    detalle = client.get(f"{API}/brigadas/{brigada['id']}", headers=como("mesa")).json()
    assert detalle["salidas"][0]["personas_con_puntos"] == 2
