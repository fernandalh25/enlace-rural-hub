"""API de cobranza, recaudación, fondos y caja (etapas 8 y 9), con datos ficticios.

Usa el mundo de tests/test_api.py y la planeación sintética de tests/test_api_presupuesto.py
(cuota de 2401 en parcialidades de 600, 600, 600 y 601; un fondo de 1000 por comunidad y
microproyecto). Los archivos se guardan en un directorio temporal de cada prueba.
"""

import stat
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Comunidad,
    Fondo,
    FondoPeriodo,
    Gasto,
    GastoOperativoConfig,
    Importacion,
    Ingreso,
    MovimientoCaja,
    Microproyecto,
    Pago,
    PresupuestoSemestral,
    ReportePago,
    SaldoHistorico,
)
from tests.test_api import client, como, login, mundo  # noqa: F401
from tests.test_api_presupuesto import _clave, _fondos, planeacion  # noqa: F401

API = "/api/presupuesto"
YO = "/api/finanzas"
DIA = date(2026, 9, 1)
PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture(autouse=True)
def almacen(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPROBANTES_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def fondos(session: Session, o26, planeacion):  # noqa: F811
    _fondos(session, o26.id)

    def fp(comunidad: str, mp: str | None = None) -> FondoPeriodo:
        consulta = (
            select(FondoPeriodo)
            .join(Fondo, Fondo.id == FondoPeriodo.fondo_id)
            .join(Comunidad, Comunidad.id == Fondo.comunidad_id)
            .where(Comunidad.nombre == comunidad, FondoPeriodo.periodo_id == o26.id)
        )
        if mp is None:
            consulta = consulta.where(Fondo.microproyecto_id.is_(None))
        else:
            consulta = consulta.join(Microproyecto, Microproyecto.id == Fondo.microproyecto_id)
            consulta = consulta.where(Microproyecto.codigo == mp)
        return session.scalars(consulta).one()

    return fp


def subir(client, headers, contenido: bytes | None = None, tipo: str = "image/png"):  # noqa: F811
    contenido = contenido if contenido is not None else PNG + uuid.uuid4().bytes
    return client.post(
        f"{YO}/archivos",
        content=contenido,
        headers={**headers, "Content-Type": tipo, "X-Nombre-Archivo": "ticket%20ficticio.png"},
    )


def asignar(client, como, mundo, *cuotas):  # noqa: F811
    cuerpo = [
        {"integrante_id": mundo.ids[alias], **extra}
        for alias, extra in ((c, {}) if isinstance(c, str) else c for c in cuotas)
    ]
    return client.post(f"{API}/semestres/O26/cuotas", json={"cuotas": cuerpo}, headers=como("mesa"))


def pagar(client, como, mundo, alias, monto, clave=None):  # noqa: F811
    return client.post(
        f"{API}/pagos",
        json={"integrante_id": mundo.ids[alias], "monto": monto, "fecha": DIA.isoformat()},
        headers={**como("mesa"), **(clave or _clave())},
    )


def estado(client, como, mundo, alias):  # noqa: F811
    respuesta = client.get(f"{API}/integrantes/{mundo.ids[alias]}/estado-cuenta", headers=como("mesa"))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def fondo(client, como, fp_id, alias="mesa"):  # noqa: F811
    respuesta = client.get(f"{YO}/fondos/{fp_id}", headers=como(alias))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


# ------------------------------------------------------------------ Cuotas


def test_las_cuotas_se_asignan_explicitamente(client, como, mundo, planeacion):  # noqa: F811
    inicial = client.get(f"{API}/semestres/O26/cuotas", headers=como("mesa")).json()
    assert inicial["cuotas"] == [] and len(inicial["sin_cuota"]) == 8

    sin_motivo = asignar(client, como, mundo, "vol_pf", ("vol_pd", {"tipo": "CUOTA_CERO"}))
    assert sin_motivo.status_code == 422
    assert client.get(f"{API}/semestres/O26/cuotas", headers=como("mesa")).json()["cuotas"] == []

    creadas = asignar(
        client, como, mundo, "vol_pf",
        ("vol_pd", {"tipo": "CUOTA_CERO", "motivo": "Beca ficticia"}),
        ("vol_sf", {"tipo": "ESPECIAL", "monto": "1000", "motivo": "Acuerdo ficticio"}),
    )  # fmt: skip
    assert creadas.status_code == 201, creadas.text
    assert creadas.json()["asignadas"] == 3
    assert asignar(client, como, mundo, "vol_pf").status_code == 422  # ya tiene cuota

    tabla = client.get(f"{API}/semestres/O26/cuotas", headers=como("mesa")).json()
    por_persona = {f["integrante_id"]: f for f in tabla["cuotas"]}
    pf, pd, sf = (por_persona[mundo.ids[a]] for a in ("vol_pf", "vol_pd", "vol_sf"))
    assert (pf["monto"], pf["pendiente"], pf["estado"]) == ("2401.00", "2401.00", "SIN_PAGO")
    assert (pd["monto"], pd["pendiente"], pd["estado"]) == ("0.00", "0.00", "CUOTA_CERO")
    assert (sf["monto"], sf["pendiente"]) == ("1000.00", "1000.00")
    assert len(tabla["sin_cuota"]) == 5
    assert tabla["totales"]["cuotas"] == "3401.00"

    cuenta = estado(client, como, mundo, "vol_pf")
    assert [o["monto"] for o in cuenta["obligaciones"]] == ["600.00", "600.00", "600.00", "601.00"]
    assert [o["monto"] for o in estado(client, como, mundo, "vol_sf")["obligaciones"]] == ["1000.00"]


def test_pago_se_aplica_a_lo_mas_antiguo_y_no_se_duplica(client, como, mundo, planeacion, session):  # noqa: F811
    asignar(client, como, mundo, "vol_pf")
    clave = _clave()
    primero = pagar(client, como, mundo, "vol_pf", "1300", clave)
    assert primero.status_code == 201, primero.text
    assert [a["monto"] for a in primero.json()["aplicaciones"]] == ["600.00", "600.00", "100.00"]
    repetido = pagar(client, como, mundo, "vol_pf", "1300", clave)
    assert repetido.json()["pago_id"] == primero.json()["pago_id"]
    assert session.scalar(select(func.count()).select_from(Pago)) == 1
    assert session.scalar(select(func.count()).select_from(MovimientoCaja)) == 1

    pagar(client, como, mundo, "vol_pf", "1500")
    resumen = estado(client, como, mundo, "vol_pf")["resumen"]
    assert resumen["total_pagado"] == "2800.00"
    assert resumen["pendiente_semestre_actual"] == "0.00"
    assert resumen["saldo_a_favor"] == "399.00"

    futuro = client.post(
        f"{API}/pagos", json={"integrante_id": mundo.ids["vol_pf"], "monto": "10", "fecha": "2099-01-01"},
        headers={**como("mesa"), **_clave()},
    )  # fmt: skip
    assert futuro.status_code == 422


def test_anular_pago_deja_reverso_y_restaura_el_adeudo(client, como, mundo, planeacion):  # noqa: F811
    asignar(client, como, mundo, "vol_pf")
    pago_id = pagar(client, como, mundo, "vol_pf", "700").json()["pago_id"]
    url = f"{API}/pagos/{pago_id}/anulacion"
    assert client.post(url, json={"motivo": ""}, headers=como("mesa")).status_code == 422
    assert client.post(url, json={"motivo": "Captura duplicada"}, headers=como("mesa")).status_code == 200
    assert client.post(url, json={"motivo": "Otra vez"}, headers=como("mesa")).status_code == 409

    resumen = estado(client, como, mundo, "vol_pf")["resumen"]
    assert (resumen["pendiente_semestre_actual"], resumen["total_pagado"]) == ("2401.00", "0.00")
    caja = client.get(f"{API}/semestres/O26/caja", headers=como("mesa")).json()
    assert [m["efecto_central"] for m in caja["movimientos"]] == ["700.00", "-700.00"]
    assert caja["totales"]["neto_central"] == "0.00"


def test_saldo_a_favor_se_aplica_despues(client, como, mundo, planeacion):  # noqa: F811
    pagar(client, como, mundo, "vol_pf", "800")
    assert estado(client, como, mundo, "vol_pf")["resumen"]["saldo_a_favor"] == "800.00"
    url = f"{API}/integrantes/{mundo.ids['vol_pf']}/aplicacion-saldo"
    assert client.post(url, headers=como("mesa")).status_code == 422  # sin adeudos
    asignar(client, como, mundo, "vol_pf")
    aplicado = client.post(url, headers=como("mesa"))
    assert [a["monto"] for a in aplicado.json()["aplicaciones"]] == ["600.00", "200.00"]
    resumen = estado(client, como, mundo, "vol_pf")["resumen"]
    assert (resumen["saldo_a_favor"], resumen["pendiente_semestre_actual"]) == ("0.00", "1601.00")


def test_ajustes_guardan_saldo_anterior_y_respetan_limites(client, como, mundo, planeacion):  # noqa: F811
    asignar(client, como, mundo, "vol_pf")
    obligaciones = estado(client, como, mundo, "vol_pf")["obligaciones"]
    primera, ultima = obligaciones[0]["id"], obligaciones[-1]["id"]

    def ajuste(**cuerpo):
        return client.post(f"{API}/ajustes", json={"motivo": "Ficticio", **cuerpo}, headers=como("mesa"))

    assert ajuste(tipo="REDONDEO", obligacion_id=ultima, monto="-1.01").status_code == 422
    redondeo = ajuste(tipo="REDONDEO", obligacion_id=ultima, monto="-1")
    assert redondeo.json()["saldo_anterior"] == "601.00" and redondeo.json()["saldo_posterior"] == "600.00"
    assert ajuste(tipo="CORRECCION", obligacion_id=primera, monto="-700").status_code == 422
    cancelada = ajuste(tipo="CANCELACION", obligacion_id=primera)
    assert cancelada.status_code == 201 and cancelada.json()["monto"] == "-600.00"
    assert ajuste(tipo="CANCELACION", obligacion_id=primera).status_code == 422
    assert ajuste(tipo="CORRECCION", obligacion_id=primera, pago_id=1, monto="1").status_code == 422

    cuenta = estado(client, como, mundo, "vol_pf")
    assert cuenta["resumen"]["pendiente_semestre_actual"] == "1800.00"
    assert len(cuenta["ajustes"]) == 2
    # Un ajuste no mueve la caja.
    assert client.get(f"{API}/semestres/O26/caja", headers=como("mesa")).json()["movimientos"] == []


def test_antecedente_a_favor_se_vuelve_pago_historico(client, como, mundo, planeacion, session, o26):  # noqa: F811
    importacion = Importacion(
        periodo_id=o26.id, tipo="CUOTAS", commit_sha="prueba", checksum_sha256="2" * 64,
        estado="COMPLETADA", filas_leidas=1, reporte={},
    )  # fmt: skip
    session.add(importacion)
    session.flush()
    saldo = SaldoHistorico(
        periodo_id=o26.id, nombre_origen="Persona Ficticia Antigua", tipo="A_FAVOR",
        monto=Decimal("150"), importacion_id=importacion.id,
    )  # fmt: skip
    session.add(saldo)
    session.commit()

    lista = client.get(f"{API}/antecedentes", headers=como("mesa")).json()
    assert [(a["id"], a["integrante_id"]) for a in lista] == [(saldo.id, None)]
    url = f"{API}/antecedentes/{saldo.id}/liga"
    ligado = client.post(url, json={"integrante_id": mundo.ids["vol_pf"]}, headers=como("mesa"))
    assert ligado.status_code == 200 and ligado.json()["pago_id"]
    assert client.post(url, json={"integrante_id": mundo.ids["vol_pf"]}, headers=como("mesa")).status_code == 409
    resumen = estado(client, como, mundo, "vol_pf")["resumen"]
    assert (resumen["saldo_a_favor"], resumen["total_pagado"]) == ("150.00", "150.00")
    # El saldo histórico no entra a la caja del semestre.
    assert client.get(f"{API}/semestres/O26/caja", headers=como("mesa")).json()["movimientos"] == []


# ------------------------------------------------------------------ Comprobantes


def test_archivos_se_validan_y_se_guardan_privados(client, como, mundo, almacen):  # noqa: F811
    headers = como("vol_pf")
    assert subir(client, headers, b"").status_code == 422
    assert subir(client, headers, b"texto que no es imagen", "text/plain").status_code == 422
    assert subir(client, headers, PNG + b"x", "application/pdf").status_code == 422
    grande = subir(client, headers, PNG + bytes(10 * 1024 * 1024))
    assert grande.status_code == 413

    contenido = PNG + b"ficticio"
    subido = subir(client, headers, contenido)
    assert subido.status_code == 201, subido.text
    assert subido.json()["nombre_original"] == "ticket ficticio.png"
    assert subir(client, headers, contenido).status_code == 409  # mismo archivo

    [archivo] = [p for p in almacen.rglob("*.png")]
    assert archivo.read_bytes() == contenido
    assert stat.S_IMODE(archivo.stat().st_mode) == 0o600

    url = f"{YO}/archivos/{subido.json()['id']}"
    propio = client.get(url, headers=headers)
    assert propio.status_code == 200 and propio.content == contenido
    assert propio.headers["cache-control"] == "private, no-store"
    assert propio.headers["content-disposition"].startswith("attachment")
    assert client.get(url, headers=como("mesa")).status_code == 200
    for ajeno in ("coord", "coord_fap"):
        assert client.get(url, headers=como(ajeno)).status_code == 404
    assert client.get(url).status_code == 401


def test_comprobante_de_pago_se_valida_una_sola_vez(client, como, mundo, planeacion, session):  # noqa: F811
    asignar(client, como, mundo, "vol_pf")
    archivo = subir(client, como("vol_pf")).json()["id"]
    cuerpo = {"monto": "600", "fecha_pago": DIA.isoformat(), "comprobante_id": archivo}
    reporte = client.post(f"{YO}/yo/comprobantes-pago", json=cuerpo, headers={**como("vol_pf"), **_clave()})
    assert reporte.status_code == 201, reporte.text
    assert reporte.json()["estado"] == "PENDIENTE"
    # No paga nada hasta que Mesa lo valida.
    assert estado(client, como, mundo, "vol_pf")["resumen"]["total_pagado"] == "0.00"
    # El mismo archivo no respalda otro comprobante, ni de otra persona.
    otra = client.post(f"{YO}/yo/comprobantes-pago", json=cuerpo, headers={**como("vol_pf"), **_clave()})
    assert otra.status_code == 409
    ajeno = client.post(f"{YO}/yo/comprobantes-pago", json=cuerpo, headers={**como("coord"), **_clave()})
    assert ajeno.status_code == 404

    [pendiente] = client.get(f"{API}/comprobantes-pago?estado=PENDIENTE", headers=como("mesa")).json()
    url = f"{API}/comprobantes-pago/{pendiente['id']}"
    validado = client.post(f"{url}/validacion", json={"version": pendiente["version"]}, headers=como("mesa"))
    assert validado.status_code == 200, validado.text
    assert client.post(f"{url}/validacion", json={"version": pendiente["version"] + 1},
                       headers=como("mesa")).status_code == 409  # fmt: skip
    assert session.scalar(select(func.count()).select_from(Pago)) == 1
    pago = session.get(Pago, validado.json()["pago_id"])
    movimiento = session.scalars(select(MovimientoCaja).where(MovimientoCaja.pago_id == pago.id)).one()
    assert movimiento.comprobante_id == archivo

    mio = client.get(f"{YO}/yo/estado-cuenta", headers=como("vol_pf")).json()
    assert mio["resumen"]["total_pagado"] == "600.00"
    assert [r["estado"] for r in mio["reportes"]] == ["VALIDADO"]

    segundo = subir(client, como("vol_pf")).json()["id"]
    cuerpo["comprobante_id"] = segundo
    rechazar = client.post(f"{YO}/yo/comprobantes-pago", json=cuerpo, headers={**como("vol_pf"), **_clave()})
    reporte_id = rechazar.json()["id"]
    version = session.get(ReportePago, reporte_id).version
    sin_motivo = client.post(f"{API}/comprobantes-pago/{reporte_id}/rechazo",
                             json={"version": version, "motivo": ""}, headers=como("mesa"))  # fmt: skip
    assert sin_motivo.status_code == 422
    rechazado = client.post(f"{API}/comprobantes-pago/{reporte_id}/rechazo",
                            json={"version": version, "motivo": "No coincide"}, headers=como("mesa"))  # fmt: skip
    assert rechazado.json()["estado"] == "RECHAZADO"
    assert session.scalar(select(func.count()).select_from(Pago)) == 1


# ------------------------------------------------------------------ Alcance


def test_cada_quien_ve_solo_lo_suyo(client, como, mundo, planeacion, fondos):  # noqa: F811
    asignar(client, como, mundo, "vol_pf", "vol_pf2")
    mio = client.get(f"{YO}/yo/estado-cuenta", headers=como("vol_pf")).json()
    assert mio["integrante"]["id"] == mundo.ids["vol_pf"]
    yo = client.get(f"{YO}/yo", headers=como("vol_pf")).json()
    assert yo["administra_finanzas"] is False and yo["fondos_a_cargo"] == 0
    assert yo["estado_cuenta"]["pendiente_semestre_actual"] == "2401.00"

    for alias in ("vol_pf", "coord", "coord_com", "coord_fap"):
        ajeno = f"{API}/integrantes/{mundo.ids['vol_pf2']}/estado-cuenta"
        assert client.get(ajeno, headers=como(alias)).status_code == 403
        assert client.get(f"{YO}/fondos", headers=como(alias)).json() == []
        assert client.get(f"{YO}/fondos/{fondos('Plomosas').id}", headers=como(alias)).status_code == 404
    assert len(client.get(f"{YO}/fondos", headers=como("mesa")).json()) == len(
        client.get(f"{API}/semestres/O26/fondos", headers=como("mesa")).json()
    )


# ------------------------------------------------------------------ Fondos


def test_responsable_recibe_gasta_y_devuelve_efectivo(client, como, mundo, fondos, session):  # noqa: F811
    fap, ajeno = fondos("Plomosas", "FAP"), fondos("Huehuetlilla", "FAP")
    coord = mundo.ids["coord"]

    def custodia(tipo, monto, fp=fap, persona=coord):
        return client.post(
            f"{API}/fondos-semestre/{fp.id}/custodia",
            json={"tipo": tipo, "custodio_id": persona, "monto": monto, "fecha": DIA.isoformat()},
            headers={**como("mesa"), **_clave()},
        )

    assert custodia("ENTREGA", "500").status_code == 422  # aún no es responsable
    alta = client.post(f"{API}/fondos/{fap.fondo_id}/responsables", json={"integrante_id": coord},
                       headers=como("mesa"))  # fmt: skip
    assert alta.status_code == 201, alta.text
    assert client.post(f"{API}/fondos/{fap.fondo_id}/responsables", json={"integrante_id": coord},
                       headers=como("mesa")).status_code == 409  # fmt: skip

    visibles = client.get(f"{YO}/fondos", headers=como("coord")).json()
    assert [f["fondo_periodo_id"] for f in visibles] == [fap.id]
    assert client.get(f"{YO}/fondos/{ajeno.id}", headers=como("coord")).status_code == 404
    assert client.get(f"{YO}/yo", headers=como("coord")).json()["fondos_a_cargo"] == 1

    assert custodia("ENTREGA", "1000.01").status_code == 422  # más que el disponible
    entrega = custodia("ENTREGA", "500")
    assert entrega.status_code == 201, entrega.text
    assert fondo(client, como, fap.id, "coord")["en_custodia"] == "500.00"

    def gasto(monto, fp=fap, alias="coord", comprobante=None):
        return client.post(
            f"{YO}/fondos/{fp.id}/gastos",
            json={"monto": monto, "fecha": DIA.isoformat(), "descripcion": "Material ficticio",
                  "comprobante_id": comprobante},
            headers={**como(alias), **_clave()},
        )  # fmt: skip

    assert gasto("600").status_code == 422  # más que lo que tiene en custodia
    assert gasto("100", fp=ajeno).status_code == 404
    hecho = gasto("200", comprobante=subir(client, como("coord")).json()["id"])
    assert hecho.status_code == 201, hecho.text
    datos = fondo(client, como, fap.id, "coord")
    assert (datos["en_custodia"], datos["gastado"], datos["disponible"]) == ("300.00", "200.00", "800.00")
    assert datos["gastos_por_comprobar"] == 1

    [registrado] = datos["gastos"]
    comprobar = client.post(f"{API}/gastos/{registrado['id']}/comprobacion",
                            json={"version": registrado["version"]}, headers=como("mesa"))  # fmt: skip
    assert comprobar.status_code == 200 and comprobar.json()["comprobacion"] == "COMPROBADO"
    assert fondo(client, como, fap.id)["comprobado"] == "200.00"
    # El responsable puede descargar la factura de su fondo; otra coordinación no.
    comprobante = session.get(Gasto, registrado["id"]).comprobante_id
    assert client.get(f"{YO}/archivos/{comprobante}", headers=como("coord")).status_code == 200
    assert client.get(f"{YO}/archivos/{comprobante}", headers=como("coord_fap")).status_code == 404

    responsable_id = alta.json()["id"]
    retiro = f"{API}/responsables/{responsable_id}/retiro"
    assert client.post(retiro, json={"motivo": "Cambio"}, headers=como("mesa")).status_code == 422
    assert custodia("DEVOLUCION", "300.01").status_code == 422
    assert custodia("DEVOLUCION", "300").status_code == 201
    assert client.post(retiro, json={"motivo": "Cambio"}, headers=como("mesa")).status_code == 200
    assert client.get(f"{YO}/fondos", headers=como("coord")).json() == []

    caja = client.get(f"{API}/semestres/O26/caja", headers=como("mesa")).json()
    assert [(m["tipo"], m["efecto_central"], m["efecto_custodia"]) for m in caja["movimientos"]] == [
        ("ENTREGA", "-500.00", "500.00"),
        ("EGRESO", "0.00", "-200.00"),
        ("DEVOLUCION", "300.00", "-300.00"),
    ]
    assert caja["totales"]["neto_central"] == "-200.00"
    assert caja["totales"]["custodias"] == []


def test_reverso_de_entrega(client, como, mundo, fondos):  # noqa: F811
    fap = fondos("Plomosas", "FAP")
    client.post(f"{API}/fondos/{fap.fondo_id}/responsables", json={"integrante_id": mundo.ids["coord"]},
                headers=como("mesa"))  # fmt: skip
    entrega = client.post(
        f"{API}/fondos-semestre/{fap.id}/custodia",
        json={"tipo": "ENTREGA", "custodio_id": mundo.ids["coord"], "monto": "400", "fecha": DIA.isoformat()},
        headers={**como("mesa"), **_clave()},
    ).json()  # fmt: skip
    url = f"{API}/movimientos-caja/{entrega['movimiento_id']}/reverso"
    assert client.post(url, json={"motivo": "Error de captura"}, headers=como("mesa")).status_code == 201
    assert client.post(url, json={"motivo": "Otra vez"}, headers=como("mesa")).status_code == 409
    assert fondo(client, como, fap.id)["en_custodia"] == "0.00"


def test_gasto_central_con_asignaciones(client, como, fondos, session, o26):  # noqa: F811
    general, fap = fondos("Plomosas"), fondos("Plomosas", "FAP")
    operativo = session.scalars(
        select(GastoOperativoConfig.id).where(GastoOperativoConfig.periodo_id == o26.id)
    ).one()
    # El detalle del semestre da el id que el formulario de gastos necesita.
    detalle = client.get(f"{API}/semestres/O26", headers=como("mesa")).json()
    assert [g["id"] for g in detalle["gastos_operativos"]] == [operativo]

    def gasto(categoria, monto, *asignaciones):
        return client.post(
            f"{API}/semestres/O26/gastos",
            json={"categoria": categoria, "monto": monto, "fecha": DIA.isoformat(),
                  "descripcion": "Gasto ficticio", "asignaciones": list(asignaciones)},
            headers={**como("mesa"), **_clave()},
        )  # fmt: skip

    descuadre = gasto("PRESUPUESTO_COMUNIDAD", "300", {"monto": "200", "fondo_periodo_id": general.id})
    assert descuadre.status_code == 422
    assert gasto("PRESUPUESTO_MP", "300", {"monto": "300", "fondo_periodo_id": general.id}).status_code == 422
    assert gasto("PRESUPUESTO_COMUNIDAD", "1200", {"monto": "1200", "fondo_periodo_id": general.id}).status_code == 422
    repartido = gasto(
        "ADMINISTRATIVO", "500",
        {"monto": "100", "fondo_periodo_id": general.id},
        {"monto": "150", "fondo_periodo_id": fap.id},
        {"monto": "250", "gasto_operativo_id": operativo},
    )  # fmt: skip
    assert repartido.status_code == 201, repartido.text
    assert fondo(client, como, general.id)["gastado"] == "100.00"
    assert fondo(client, como, fap.id)["disponible"] == "850.00"

    gasto_id = repartido.json()["id"]
    lista = client.get(f"{API}/semestres/O26/gastos?comprobacion=PENDIENTE", headers=como("mesa")).json()
    version = next(g["version"] for g in lista if g["id"] == gasto_id)
    sin_factura = client.post(f"{API}/gastos/{gasto_id}/comprobacion", json={"version": version},
                              headers=como("mesa"))  # fmt: skip
    assert sin_factura.status_code == 422
    anulado = client.post(f"{API}/gastos/{gasto_id}/anulacion",
                          json={"version": version, "motivo": "Duplicado"}, headers=como("mesa"))  # fmt: skip
    assert anulado.status_code == 200, anulado.text
    assert fondo(client, como, fap.id)["disponible"] == "1000.00"
    caja = client.get(f"{API}/semestres/O26/caja", headers=como("mesa")).json()
    assert caja["totales"]["neto_central"] == "0.00"


def test_cambio_de_fondo_y_donativo_asignado(client, como, fondos, session):  # noqa: F811
    fap = fondos("Plomosas", "FAP")
    cambio = client.patch(f"{API}/fondos-semestre/{fap.id}",
                          json={"version": fap.version, "asignacion_nueva": "1500"}, headers=como("mesa"))  # fmt: skip
    assert cambio.status_code == 200, cambio.text
    assert cambio.json()["asignado"] == "1500.00"

    def donativo(**extra):
        return client.post(
            f"{API}/semestres/O26/ingresos",
            json={"tipo": "DONATIVO", "monto": "1000", "fecha": DIA.isoformat(),
                  "descripcion": "Donativo ficticio", **extra},
            headers={**como("mesa"), **_clave()},
        )  # fmt: skip

    hecho = donativo(fondo_periodo_id=fap.id, monto_fondo="600")
    assert hecho.status_code == 201, hecho.text
    assert fondo(client, como, fap.id)["asignado"] == "2100.00"
    ingreso_id = hecho.json()["id"]

    asignacion = f"{API}/fondos-semestre/{fap.id}/asignaciones"
    de_mas = {"origen": "DONATIVO", "monto": "500", "ingreso_id": ingreso_id, "motivo": "Resto"}
    assert client.post(asignacion, json=de_mas, headers=como("mesa")).status_code == 422
    resto = client.post(asignacion, json={**de_mas, "monto": "400"}, headers=como("mesa"))
    assert resto.status_code == 201 and resto.json()["asignado"] == "2500.00"
    negativo = {"origen": "CORRECCION", "monto": "-2600", "motivo": "Corrección ficticia"}
    assert client.post(asignacion, json=negativo, headers=como("mesa")).status_code == 422

    anular = f"{API}/ingresos/{ingreso_id}/anulacion"
    assert client.post(anular, json={"motivo": "Error"}, headers=como("mesa")).status_code == 422
    libre = donativo().json()["id"]
    assert client.post(f"{API}/ingresos/{libre}/anulacion", json={"motivo": "Error"},
                       headers=como("mesa")).status_code == 200  # fmt: skip
    ingresos = client.get(f"{API}/semestres/O26/ingresos?tipo=DONATIVO", headers=como("mesa")).json()
    assert len(ingresos) == 2
    assert session.scalar(select(func.count()).select_from(Ingreso)) == 2


# ------------------------------------------------------------------ Reembolsos


def test_reembolso_se_paga_una_sola_vez(client, como, mundo, fondos, session):  # noqa: F811
    general, fap, ajeno = fondos("Plomosas"), fondos("Plomosas", "FAP"), fondos("Huehuetlilla")
    posibles = client.get(f"{YO}/yo/fondos-reembolso?periodo=O26", headers=como("vol_pf")).json()
    assert {f["fondo_periodo_id"] for f in posibles} == {general.id, fap.id}

    factura = subir(client, como("vol_pf"), b"%PDF-1.4 ficticio", "application/pdf").json()["id"]
    cuerpo = {"fondo_periodo_id": ajeno.id, "monto": "300", "concepto": "Pintura ficticia",
              "fecha_gasto": DIA.isoformat(), "comprobante_id": factura}  # fmt: skip
    url = f"{YO}/yo/reembolsos"
    assert client.post(url, json=cuerpo, headers={**como("vol_pf"), **_clave()}).status_code == 404
    pedido = client.post(url, json={**cuerpo, "fondo_periodo_id": fap.id}, headers={**como("vol_pf"), **_clave()})
    assert pedido.status_code == 201, pedido.text
    reembolso_id = pedido.json()["id"]

    [pendiente] = client.get(f"{API}/reembolsos?estado=PENDIENTE", headers=como("mesa")).json()
    aprobado = client.post(f"{API}/reembolsos/{reembolso_id}/aprobacion",
                           json={"version": pendiente["version"]}, headers=como("mesa"))  # fmt: skip
    assert aprobado.status_code == 200, aprobado.text
    datos = fondo(client, como, fap.id)
    assert (datos["comprometido"], datos["disponible"]) == ("300.00", "700.00")

    clave = _clave()
    pago = {"version": aprobado.json()["version"], "fecha": DIA.isoformat()}
    pagado = client.post(f"{API}/reembolsos/{reembolso_id}/pago", json=pago, headers={**como("mesa"), **clave})
    assert pagado.status_code == 201, pagado.text
    repetido = client.post(f"{API}/reembolsos/{reembolso_id}/pago", json=pago, headers={**como("mesa"), **clave})
    assert repetido.json() == pagado.json()
    otra_clave = client.post(f"{API}/reembolsos/{reembolso_id}/pago", json=pago, headers={**como("mesa"), **_clave()})
    assert otra_clave.status_code in (409, 422)
    assert session.scalar(select(func.count()).select_from(Gasto).where(Gasto.categoria == "REEMBOLSO")) == 1

    datos = fondo(client, como, fap.id)
    assert (datos["comprometido"], datos["gastado"], datos["disponible"]) == ("0.00", "300.00", "700.00")
    gasto = session.get(Gasto, pagado.json()["gasto_id"])
    anular = client.post(f"{API}/gastos/{gasto.id}/anulacion",
                         json={"version": gasto.version, "motivo": "No"}, headers=como("mesa"))  # fmt: skip
    assert anular.status_code == 422
    [mio] = client.get(url, headers=como("vol_pf")).json()
    assert mio["estado"] == "PAGADO"
    assert client.get(url, headers=como("coord")).json() == []


def test_reembolso_rechazado_no_compromete(client, como, fondos):  # noqa: F811
    fap = fondos("Plomosas", "FAP")
    factura = subir(client, como("vol_pf")).json()["id"]
    pedido = client.post(
        f"{YO}/yo/reembolsos",
        json={"fondo_periodo_id": fap.id, "monto": "1200", "concepto": "Ficticio",
              "fecha_gasto": DIA.isoformat(), "comprobante_id": factura},
        headers={**como("vol_pf"), **_clave()},
    ).json()  # fmt: skip
    [r] = client.get(f"{API}/reembolsos", headers=como("mesa")).json()
    url = f"{API}/reembolsos/{pedido['id']}"
    assert client.post(f"{url}/aprobacion", json={"version": r["version"]}, headers=como("mesa")).status_code == 422
    rechazo = client.post(f"{url}/rechazo", json={"version": r["version"], "motivo": "Excede el fondo"},
                          headers=como("mesa"))  # fmt: skip
    assert rechazo.json()["estado"] == "RECHAZADO"
    assert fondo(client, como, fap.id)["disponible"] == "1000.00"


# ------------------------------------------------------------------ Recaudación


def test_rifa_y_cumplimiento(client, como, mundo, planeacion):  # noqa: F811
    creada = client.post(
        f"{API}/semestres/O26/rifas",
        json={"codigo": "R1", "nombre": "Rifa ficticia", "boletos_por_integrante": 4, "precio_boleto": "50"},
        headers=como("mesa"),
    )  # fmt: skip
    assert creada.status_code == 201, creada.text
    rifa = creada.json()
    assert client.post(f"{API}/semestres/O26/rifas", json={**{k: rifa[k] for k in ("codigo", "nombre")},
                       "boletos_por_integrante": 4, "precio_boleto": "50"},
                       headers=como("mesa")).status_code == 409  # fmt: skip

    asignadas = client.post(f"{API}/rifas/{rifa['id']}/participaciones", json={}, headers=como("mesa"))
    assert asignadas.json()["asignadas"] == 8
    assert asignadas.json()["rifa"]["esperado"] == "1600.00"
    participacion = next(p for p in asignadas.json()["rifa"]["detalle"]
                         if p["integrante_id"] == mundo.ids["vol_pf"])  # fmt: skip

    def entregar(boletos):
        return client.post(
            f"{API}/participaciones-rifa/{participacion['id']}/entregas",
            json={"boletos": boletos, "fecha": DIA.isoformat()},
            headers={**como("mesa"), **_clave()},
        )

    assert entregar(2).json()["monto"] == "100.00"
    final = entregar(2).json()["rifa"]
    assert final["recaudado"] == "200.00" and final["por_estado"]["CUMPLIDO"] == 1

    precio = client.patch(f"{API}/rifas/{rifa['id']}", json={"version": final["version"], "precio_boleto": "60"},
                          headers=como("mesa"))  # fmt: skip
    assert precio.status_code == 422
    [mia] = client.get(f"{YO}/yo/estado-cuenta", headers=como("vol_pf")).json()["rifas"]
    assert (mia["estado"], mia["entregado"], mia["boletos_vendidos"]) == ("CUMPLIDO", "200.00", 4)


def test_evento_con_ventas_e_insumos(client, como, planeacion):  # noqa: F811
    evento = client.post(
        f"{API}/semestres/O26/eventos",
        json={"nombre": "Kermés ficticia", "fecha_inicio": DIA.isoformat(), "fecha_fin": DIA.isoformat()},
        headers={**como("mesa"), **_clave()},
    )  # fmt: skip
    assert evento.status_code == 201, evento.text
    evento_id = evento.json()["id"]
    venta = client.post(
        f"{API}/semestres/O26/ingresos",
        json={"tipo": "VENTA_EVENTO", "monto": "800", "fecha": DIA.isoformat(),
              "descripcion": "Venta ficticia", "actividad_id": evento_id},
        headers={**como("mesa"), **_clave()},
    )  # fmt: skip
    assert venta.status_code == 201, venta.text
    insumos = client.post(
        f"{API}/semestres/O26/gastos",
        json={"categoria": "INSUMOS_EVENTO", "monto": "300", "fecha": DIA.isoformat(),
              "descripcion": "Insumos ficticios",
              "asignaciones": [{"monto": "300", "actividad_id": evento_id}]},
        headers={**como("mesa"), **_clave()},
    )  # fmt: skip
    assert insumos.status_code == 201, insumos.text

    detalle = client.get(f"{API}/eventos/{evento_id}", headers=como("mesa")).json()
    assert (detalle["ventas"], detalle["insumos"], detalle["resultado"]) == ("800.00", "300.00", "500.00")
    cancelar = client.patch(f"{API}/eventos/{evento_id}",
                            json={"version": detalle["version"], "estado": "CANCELADA", "motivo": "Lluvia"},
                            headers=como("mesa"))  # fmt: skip
    assert cancelar.status_code == 422
    recaudacion = client.get(f"{API}/semestres/O26/tablero", headers=como("mesa")).json()["recaudacion"]
    assert recaudacion["resultado_eventos"] == "500.00"


# ------------------------------------------------------------------ Caja y tablero


def test_apertura_de_caja_una_sola_vez(client, como, mundo, planeacion):  # noqa: F811
    pagar(client, como, mundo, "vol_pf", "1000")
    url = f"{API}/semestres/O26/apertura-caja"
    sin_cuadrar = {"saldo_general_inicial": "5000", "saldo_central": "4000", "saldo_custodia": "500",
                   "referencia": "Arqueo ficticio"}  # fmt: skip
    assert client.post(url, json=sin_cuadrar, headers=como("mesa")).status_code == 422
    apertura = client.post(url, json={**sin_cuadrar, "saldo_custodia": "1000"}, headers=como("mesa"))
    assert apertura.status_code == 201, apertura.text
    assert apertura.json()["totales"]["central"] == "5000.00"  # 4000 de apertura + 1000 de pago
    assert client.post(url, json={**sin_cuadrar, "saldo_custodia": "1000"}, headers=como("mesa")).status_code == 409

    filtrada = client.get(f"{API}/semestres/O26/caja?tipo=EGRESO", headers=como("mesa")).json()
    assert filtrada["filtrado"] is True and filtrada["movimientos"] == []


def test_simulacion_no_guarda_nada(client, como, mundo, planeacion, session, o26):  # noqa: F811
    antes = client.get(f"{API}/semestres/O26/tablero", headers=como("mesa")).json()
    assert antes["cuotas"]["sin_cuota"] == 8
    comunidad = planeacion["Plomosas"]
    simulada = client.post(
        f"{API}/semestres/O26/simulacion",
        json={"cuota": "3000",
              "tarifas": [{"comunidad_id": comunidad, "tipo_brigada": "SIMPLE", "plazas": 13, "monto": "6000"}],
              "plan": [{"comunidad_id": comunidad, "tipo_brigada": "DOBLE", "plazas": 13, "cantidad": 0}]},
        headers=como("mesa"),
    )  # fmt: skip
    assert simulada.status_code == 200, simulada.text
    cuerpo = simulada.json()

    def sin_hora(p):
        return {k: v for k, v in p.items() if k != "calculado_en"}

    assert sin_hora(cuerpo["actual"]) == sin_hora(antes["proyeccion"])
    assert Decimal(cuerpo["diferencia"]["egresos"]) == 4 * 1000 - 3 * 8000

    despues = client.get(f"{API}/semestres/O26/tablero", headers=como("mesa")).json()
    assert sin_hora(despues["proyeccion"]) == sin_hora(antes["proyeccion"])
    presupuesto = session.scalars(
        select(PresupuestoSemestral).where(PresupuestoSemestral.periodo_id == o26.id)
    ).one()
    session.refresh(presupuesto)
    assert presupuesto.cuota_total == Decimal("2401")


def test_tablero_y_pendientes(client, como, mundo, fondos):  # noqa: F811
    asignar(client, como, mundo, "vol_pf", "vol_pf2")
    pagar(client, como, mundo, "vol_pf", "1200")
    subido = subir(client, como("vol_pf")).json()["id"]
    client.post(f"{YO}/yo/comprobantes-pago",
                json={"monto": "600", "fecha_pago": DIA.isoformat(), "comprobante_id": subido},
                headers={**como("vol_pf"), **_clave()})  # fmt: skip

    tablero = client.get(f"{API}/semestres/O26/tablero", headers=como("mesa")).json()
    assert tablero["cuotas"]["totales"]["cuotas"] == "4802.00"
    assert tablero["cuotas"]["totales"]["pagado"] == "1200.00"
    assert tablero["cuotas"]["estados"] == {"PARCIAL": 1, "SIN_PAGO": 1}
    assert tablero["fondos"]["sin_responsable"] == len(tablero["fondos"]["por_fondo"])
    assert tablero["pendientes"]["comprobantes_pago"] == 1
    assert sum(Decimal(s["entradas"]) for s in tablero["flujo_semanal"]) == 1200
    assert client.get(f"{API}/semestres/O26/pendientes", headers=como("mesa")).json() == tablero["pendientes"]
