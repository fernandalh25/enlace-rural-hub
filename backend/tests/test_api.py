"""Pruebas de la API con datos ficticios.

En el mundo de prueba hay personas en dos comunidades, con distintos roles:

    Plomosas: mesa (DIA), coord (FAP), coord_com (TFE), vol_pf y vol_pf2 (FAP), vol_pd (DIA)
    Huehuetlilla: coord_fap (FAP), vol_sf (FAP)
"""

import uuid
from dataclasses import dataclass, field
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.dependencias import get_session
from app.auth.limite import limite_login
from app.auth.seguridad import Sesion, crear_token, hash_password
from app.main import app
from app.models import Comunidad, Microproyecto, Periodo, Usuario
from app.models.enums import CodigoRol
from app.services.integrantes import cambiar_rol, crear_integrante

PASSWORD = "contrasena-de-prueba"
SECRETO = "solo-pruebas-no-usar-en-produccion-0123456789"
FECHA = "2026-09-12"


@dataclass
class Mundo:
    ids: dict[str, int] = field(default_factory=dict)
    emails: dict[str, str] = field(default_factory=dict)


@pytest.fixture
def client(session):
    def _sesion():
        try:
            yield session
        except Exception:
            session.rollback()
            raise

    app.dependency_overrides[get_session] = _sesion
    limite_login.reiniciar()
    with TestClient(app) as cliente:
        yield cliente
    app.dependency_overrides.clear()


@pytest.fixture
def mundo(session, o26) -> Mundo:
    def id_de(modelo, columna, valor):
        return session.scalars(select(modelo.id).where(columna == valor)).one()

    personas = [
        ("mesa", "Plomosas", "DIA", CodigoRol.MESA, True),
        ("coord", "Plomosas", "FAP", CodigoRol.COORDINADOR, True),
        ("coord_com", "Plomosas", "TFE", CodigoRol.COORDINADOR_COMUNIDAD, True),
        ("vol_pf", "Plomosas", "FAP", CodigoRol.VOLUNTARIADO, True),
        ("vol_pf2", "Plomosas", "FAP", CodigoRol.VOLUNTARIADO, False),
        ("vol_pd", "Plomosas", "DIA", CodigoRol.VOLUNTARIADO, False),
        ("coord_fap", "Huehuetlilla", "FAP", CodigoRol.COORDINADOR_FAP, True),
        ("vol_sf", "Huehuetlilla", "FAP", CodigoRol.VOLUNTARIADO, False),
    ]
    mundo = Mundo()
    for alias, comunidad, mp, rol, con_cuenta in personas:
        integrante = crear_integrante(
            session,
            nombre=f"Ficticio {alias}",
            comunidad_id=id_de(Comunidad, Comunidad.nombre, comunidad),
            microproyecto_id=id_de(Microproyecto, Microproyecto.codigo, mp),
            periodo_id=o26.id,
            fecha_ingreso=date(2026, 8, 10),
            usuario_id=None,
        )
        mundo.ids[alias] = integrante.id
        if rol != CodigoRol.VOLUNTARIADO:
            cambiar_rol(session, integrante.id, rol, usuario_id=None)
        if con_cuenta:
            email = f"{alias}@example.com"
            session.add(
                Usuario(
                    integrante_id=integrante.id,
                    email=email,
                    password_hash=hash_password(PASSWORD),
                    debe_cambiar_password=False,
                )
            )
            mundo.emails[alias] = email
    # Confirma los datos base para que un error en una solicitud no los revierta.
    session.commit()
    return mundo


def login(client, email, password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


@pytest.fixture
def como(client, mundo):
    """Devuelve los encabezados de una sesión iniciada como esa persona."""
    tokens = {}

    def _como(alias):
        if alias not in tokens:
            respuesta = login(client, mundo.emails[alias])
            assert respuesta.status_code == 200, respuesta.text
            tokens[alias] = {"Authorization": f"Bearer {respuesta.json()['token']}"}
        return tokens[alias]

    return _como


def lote(mundo, *elementos, clase="REGISTRO", lote_id=None, **extra):
    cuerpo = {
        "lote_id": str(lote_id or uuid.uuid4()),
        "descripcion": "Brigada ficticia",
        "clase": clase,
        "elementos": [
            {"integrante_id": mundo.ids[alias], "tipo": tipo, "cantidad": cantidad}
            for alias, tipo, cantidad in elementos
        ],
    }
    if clase == "REGISTRO":
        cuerpo["fecha_actividad"] = FECHA
    return cuerpo | extra


# ---------------------------------------------------------------- Sesión


def test_login_y_me(client, mundo, como):
    yo = client.get("/api/auth/me", headers=como("vol_pf")).json()
    assert yo["rol"] == "VOLUNTARIADO"
    assert yo["alcance_puntos"] == "PROPIO"
    assert yo["integrante"] == {
        "id": mundo.ids["vol_pf"],
        "nombre": "Ficticio vol_pf",
        "comunidad": "Plomosas",
        "microproyecto": "FAP",
    }
    assert "password_hash" not in str(yo)


@pytest.mark.parametrize("alias", ["vol_pf", "mesa", "coord", "coord_fap", "coord_com"])
def test_todos_ven_el_menu_con_voluntariado_y_presupuesto(client, como, alias):
    """Con Presupuesto disponible, todos los roles tienen al menos dos módulos: nadie entra
    directo a uno. En Presupuesto, cada quien ve solo lo suyo (lo decide el backend)."""
    yo = client.get("/api/auth/me", headers=como(alias)).json()
    assert yo["modulo_inicial"] is None
    assert [m["codigo"] for m in yo["modulos"]] == ["VOLUNTARIADO", "BRIGADAS", "PRESUPUESTOS", "FAP"]
    assert [m["disponible"] for m in yo["modulos"]] == [True, False, True, False]
    presupuesto = next(m for m in yo["modulos"] if m["codigo"] == "PRESUPUESTOS")
    assert presupuesto["acceso"] == ("EDICION" if alias == "mesa" else "LECTURA")


def test_login_incorrecto_no_revela_si_el_correo_existe(client, mundo):
    existente = login(client, mundo.emails["mesa"], "incorrecta")
    inexistente = login(client, "nadie@example.com", "incorrecta")
    assert existente.status_code == inexistente.status_code == 401
    assert existente.json() == inexistente.json()


def test_login_acepta_mayusculas_y_espacios_en_el_correo(client, mundo):
    assert login(client, "  MESA@Example.com ").status_code == 200


def test_bloqueo_tras_cinco_intentos(client, mundo):
    for _ in range(5):
        assert login(client, mundo.emails["mesa"], "incorrecta").status_code == 401
    assert login(client, mundo.emails["mesa"]).status_code == 429


@pytest.mark.parametrize(
    "encabezados",
    [{}, {"Authorization": "Bearer basura"}, {"Authorization": "Basic abc"}],
)
def test_sin_sesion_valida_responde_401(client, encabezados):
    assert client.get("/api/integrantes", headers=encabezados).status_code == 401


def test_token_vencido_o_con_otra_firma_responde_401(client, mundo):
    sesion = Sesion(
        usuario_id=1,
        integrante_id=mundo.ids["mesa"],
        rol=CodigoRol.MESA,
        comunidad_id=1,
        microproyecto_id=1,
        debe_cambiar_password=False,
    )
    otra_firma, _ = crear_token(sesion, "otra-firma-" * 4)
    assert (
        client.get("/api/integrantes", headers={"Authorization": f"Bearer {otra_firma}"})
    ).status_code == 401


def test_cuenta_o_persona_inactiva_no_puede_entrar(client, mundo, como):
    mesa = como("mesa")
    client.patch(
        f"/api/integrantes/{mundo.ids['vol_pf']}/cuenta", json={"activo": False}, headers=mesa
    )
    assert login(client, mundo.emails["vol_pf"]).status_code == 401
    client.patch(
        f"/api/integrantes/{mundo.ids['vol_pf']}/cuenta", json={"activo": True}, headers=mesa
    )
    assert login(client, mundo.emails["vol_pf"]).status_code == 200
    client.patch(f"/api/integrantes/{mundo.ids['vol_pf']}", json={"activo": False}, headers=mesa)
    assert login(client, mundo.emails["vol_pf"]).status_code == 401


def test_el_rol_queda_fijo_hasta_el_siguiente_inicio_de_sesion(client, mundo, como):
    viejo = como("coord")
    respuesta = client.put(
        f"/api/integrantes/{mundo.ids['coord']}/rol",
        json={"rol": "VOLUNTARIADO"},
        headers=como("mesa"),
    )
    assert respuesta.json()["rol"]["codigo"] == "VOLUNTARIADO"
    # La sesión anterior conserva el rol con el que se inició.
    assert client.get("/api/auth/me", headers=viejo).json()["rol"] == "COORDINADOR"
    nuevo = login(client, mundo.emails["coord"]).json()["token"]
    yo = client.get("/api/auth/me", headers={"Authorization": f"Bearer {nuevo}"}).json()
    assert yo["rol"] == "VOLUNTARIADO"


def test_la_sesion_dura_cuatro_horas(client, mundo):
    from datetime import datetime, timedelta

    respuesta = login(client, mundo.emails["mesa"]).json()
    expira = datetime.fromisoformat(respuesta["expira_en"])
    restante = expira - datetime.now(expira.tzinfo)
    assert timedelta(hours=3, minutes=59) < restante <= timedelta(hours=4)


# ---------------------------------------------------------------- Contraseña temporal


def test_flujo_de_contrasena_temporal(client, mundo, como):
    mesa = como("mesa")
    creada = client.post(
        f"/api/integrantes/{mundo.ids['vol_pd']}/cuenta",
        json={"email": "Nueva@Example.com"},
        headers=mesa,
    )
    assert creada.status_code == 201
    temporal = creada.json()["password_temporal"]
    assert creada.json()["email"] == "nueva@example.com"

    # Con la contraseña temporal solo se puede consultar /me y cambiarla.
    sesion = login(client, "nueva@example.com", temporal).json()
    assert sesion["debe_cambiar_password"] is True
    temporal_h = {"Authorization": f"Bearer {sesion['token']}"}
    assert client.get("/api/auth/me", headers=temporal_h).status_code == 200
    assert client.get("/api/integrantes", headers=temporal_h).status_code == 403

    corta = client.post(
        "/api/auth/cambiar-password",
        json={"password_actual": temporal, "password_nueva": "corta"},
        headers=temporal_h,
    )
    assert corta.status_code == 422
    cambio = client.post(
        "/api/auth/cambiar-password",
        json={"password_actual": temporal, "password_nueva": "mi-nueva-contrasena"},
        headers=temporal_h,
    )
    assert cambio.status_code == 200
    nuevo_h = {"Authorization": f"Bearer {cambio.json()['token']}"}
    assert client.get("/api/integrantes", headers=nuevo_h).status_code == 200
    assert login(client, "nueva@example.com", temporal).status_code == 401
    assert login(client, "nueva@example.com", "mi-nueva-contrasena").status_code == 200

    # La contraseña temporal no aparece en el expediente.
    expediente = client.get(f"/api/integrantes/{mundo.ids['vol_pd']}", headers=mesa).json()
    assert expediente["administracion"]["cuenta"] == {
        "email": "nueva@example.com",
        "activo": True,
        "debe_cambiar_password": False,
    }


def test_restablecer_contrasena(client, mundo, como):
    respuesta = client.patch(
        f"/api/integrantes/{mundo.ids['vol_pf']}/cuenta",
        json={"restablecer_password": True},
        headers=como("mesa"),
    ).json()
    assert respuesta["debe_cambiar_password"] is True
    assert login(client, mundo.emails["vol_pf"]).status_code == 401
    assert login(client, mundo.emails["vol_pf"], respuesta["password_temporal"]).status_code == 200


def test_errores_al_crear_cuentas(client, mundo, como):
    mesa = como("mesa")
    url = f"/api/integrantes/{mundo.ids['vol_pd']}/cuenta"
    assert client.post(url, json={"email": "sin-arroba"}, headers=mesa).status_code == 422
    assert client.post(url, json={"email": "mesa@example.com"}, headers=mesa).status_code == 409
    yaexiste = f"/api/integrantes/{mundo.ids['vol_pf']}/cuenta"
    assert client.post(yaexiste, json={"email": "x@example.com"}, headers=mesa).status_code == 409


def test_mesa_no_puede_desactivar_su_propia_cuenta(client, mundo, como):
    respuesta = client.patch(
        f"/api/integrantes/{mundo.ids['mesa']}/cuenta", json={"activo": False}, headers=como("mesa")
    )
    assert respuesta.status_code == 422


# ---------------------------------------------------------------- Qué ve cada rol

VISIBLES = {
    "mesa": {"mesa", "coord", "coord_com", "vol_pf", "vol_pf2", "vol_pd", "coord_fap", "vol_sf"},
    "coord": {"coord", "vol_pf", "vol_pf2"},
    "coord_fap": {"coord_fap", "vol_sf"},
    "coord_com": {"coord_com", "coord", "vol_pf", "vol_pf2", "vol_pd"},
    "vol_pf": {"vol_pf"},
}


@pytest.mark.parametrize("alias", VISIBLES)
def test_cada_rol_ve_solo_lo_que_le_corresponde(client, mundo, como, alias):
    listado = client.get("/api/integrantes?por_pagina=200", headers=como(alias)).json()
    por_id = {v: k for k, v in mundo.ids.items()}
    vistos = {por_id[e["id"]] for e in listado["elementos"] if e["id"] in por_id}
    assert vistos == VISIBLES[alias]
    assert listado["resumen"]["personas"] == len(VISIBLES[alias])

    for otro, integrante_id in mundo.ids.items():
        expediente = client.get(f"/api/integrantes/{integrante_id}", headers=como(alias))
        historial = client.get(f"/api/integrantes/{integrante_id}/movimientos", headers=como(alias))
        esperado = 200 if otro in VISIBLES[alias] else 404
        assert (expediente.status_code, historial.status_code) == (esperado, esperado), otro


def test_el_alcance_usa_el_microproyecto_actual_de_los_voluntarios(client, mundo, como):
    coord = como("coord")
    client.put(
        f"/api/integrantes/{mundo.ids['vol_pd']}/microproyecto",
        json={"microproyecto_id": 2, "desde": "2026-10-01"},  # FAP
        headers=como("mesa"),
    )
    assert client.get(f"/api/integrantes/{mundo.ids['vol_pd']}", headers=coord).status_code == 200


def test_filtros_y_resumen_del_listado(client, mundo, como):
    mesa = como("mesa")
    client.post(
        "/api/movimientos",
        json=lote(mundo, ("vol_pf", "BRIGADA_DOBLE", 1)),
        headers=mesa,
    )
    huehue = client.get("/api/integrantes?comunidad_id=1", headers=mesa).json()
    assert {e["comunidad"] for e in huehue["elementos"]} == {"Huehuetlilla"}
    fap = client.get("/api/integrantes?microproyecto_id=2&rol=VOLUNTARIADO", headers=mesa).json()
    assert {e["id"] for e in fap["elementos"]} >= {mundo.ids["vol_pf"], mundo.ids["vol_sf"]}
    buscado = client.get("/api/integrantes?busqueda=VOL_PF2", headers=mesa).json()
    assert [e["id"] for e in buscado["elementos"]] == [mundo.ids["vol_pf2"]]
    resumen = client.get("/api/integrantes?busqueda=ficticio vol_pf", headers=mesa).json()
    assert resumen["resumen"] == {
        "personas": 2,
        "con_puntos_pendientes": 2,
        "promedio_pendientes": 15.35,  # (14.7 + 16) / 2
    }
    assert client.get("/api/integrantes?busqueda=%", headers=mesa).json()["elementos"] == []


# ---------------------------------------------------------------- Solo Mesa modifica

ESCRITURAS = [
    ("post", "/api/integrantes", {"nombre": "X", "comunidad_id": 1, "microproyecto_id": 1,
                                  "fecha_ingreso": "2026-09-01"}),
    ("patch", "/api/integrantes/{vol}", {"nombre": "Otro"}),
    ("put", "/api/integrantes/{vol}/rol", {"rol": "MESA"}),
    ("put", "/api/integrantes/{vol}/microproyecto", {"microproyecto_id": 1, "desde": "2026-10-01"}),
    ("post", "/api/integrantes/{vol}/cuenta", {"email": "otra@example.com"}),
    ("patch", "/api/integrantes/{vol}/cuenta", {"restablecer_password": True}),
    ("post", "/api/movimientos", None),
    ("post", "/api/movimientos/1/reverso", {"motivo": "x"}),
]


@pytest.mark.parametrize("alias", ["coord", "coord_fap", "coord_com", "vol_pf"])
@pytest.mark.parametrize(("metodo", "ruta", "cuerpo"), ESCRITURAS)
def test_solo_mesa_puede_modificar(client, mundo, como, alias, metodo, ruta, cuerpo):
    cuerpo = cuerpo or lote(mundo, ("vol_pf", "BRIGADA_SIMPLE", 1))
    respuesta = getattr(client, metodo)(
        ruta.format(vol=mundo.ids["vol_pf"]), json=cuerpo, headers=como(alias)
    )
    assert respuesta.status_code == 403, respuesta.text


def test_la_comunidad_no_se_puede_cambiar(client, mundo, como):
    respuesta = client.patch(
        f"/api/integrantes/{mundo.ids['vol_pf']}", json={"comunidad_id": 3}, headers=como("mesa")
    )
    assert respuesta.status_code == 422


# ---------------------------------------------------------------- Registro y expediente


def test_registrar_voluntario_nuevo(client, como):
    respuesta = client.post(
        "/api/integrantes",
        json={
            "nombre": "  Persona   Nueva ",
            "comunidad_id": 1,
            "microproyecto_id": 1,
            "fecha_ingreso": "2026-09-01",
        },
        headers=como("mesa"),
    )
    assert respuesta.status_code == 201
    expediente = respuesta.json()
    assert expediente["nombre"] == "Persona Nueva"
    assert expediente["rol"]["codigo"] == "VOLUNTARIADO"
    assert expediente["saldo"] == {
        "puntos_iniciales": 16.0,
        "puntos_acumulados": 0.0,
        "puntos_pendientes": 16.0,
        "origen": "NUEVO",
    }


def test_lote_completo_y_expediente(client, mundo, como):
    mesa = como("mesa")
    respuesta = client.post(
        "/api/movimientos",
        json=lote(
            mundo,
            ("vol_pf", "BRIGADA_SIMPLE", 2),
            ("vol_pf", "BRIGADA_DOBLE", 2),
            ("vol_pf", "AUSENCIA_SIMPLE", 1),
            ("vol_pf2", "FASE_CONTACTO", 5),
        ),
        headers=mesa,
    )
    assert respuesta.status_code == 201
    assert [m["puntos"] for m in respuesta.json()["movimientos"]] == [1.4, 2.6, -0.7, 3.75]

    # El voluntario ve sus propios puntos con el desglose completo.
    expediente = client.get(f"/api/integrantes/{mundo.ids['vol_pf']}", headers=como("vol_pf"))
    datos = expediente.json()
    assert datos["saldo"]["puntos_pendientes"] == 12.7
    assert datos["progreso"] == {
        "meta_liberacion": 16.0,
        "liberacion_pct": 20.6,  # (16 − 12.7) ÷ 16
        "meta_semestre": 5.0,
        "puntos_semestre": 3.3,  # 1.4 + 2.6 − 0.7; la fase de otra persona no cuenta
        "semestre_pct": 66.0,
        "meta_semestre_cumplida": False,
    }
    assert datos["resumen"]["columnas"] == ["O26"]
    filas = {f["tipo"]: f["valores"] for f in datos["resumen"]["filas"]}
    assert filas["BRIGADA_SIMPLE"] == [2.0]
    assert filas["AUSENCIA_SIMPLE"] == [1.0]
    assert "AJUSTE_PUNTOS" not in filas
    assert datos["puede_editar"] is False
    assert datos["administracion"] is None


def test_el_mismo_lote_no_se_guarda_dos_veces(client, mundo, como):
    cuerpo = lote(mundo, ("vol_pf", "BRIGADA_SIMPLE", 1), lote_id=uuid.uuid4())
    primero = client.post("/api/movimientos", json=cuerpo, headers=como("mesa"))
    segundo = client.post("/api/movimientos", json=cuerpo, headers=como("mesa"))
    assert (primero.status_code, segundo.status_code) == (201, 200)
    assert segundo.json()["repetido"] is True
    assert segundo.json()["movimientos"] == primero.json()["movimientos"]
    expediente = client.get(f"/api/integrantes/{mundo.ids['vol_pf']}", headers=como("mesa"))
    assert expediente.json()["saldo"]["puntos_pendientes"] == 15.3


def test_si_un_elemento_falla_no_se_guarda_ninguno(client, mundo, como):
    respuesta = client.post(
        "/api/movimientos",
        json=lote(
            mundo,
            ("vol_pf", "BRIGADA_SIMPLE", 1),
            ("vol_pf2", "FASE_CONTACTO", 9),
            ("vol_pd", "BRIGADA_SIMPLE", "0.5"),
        ),
        headers=como("mesa"),
    )
    assert respuesta.status_code == 422
    errores = respuesta.json()["errores"]
    assert [e["indice"] for e in errores] == [1, 2]
    assert "máximo anual" in errores[0]["detalle"]
    historial = client.get(
        f"/api/integrantes/{mundo.ids['vol_pf']}/movimientos", headers=como("mesa")
    )
    assert historial.json()["total"] == 0


@pytest.mark.parametrize(
    "cambios",
    [
        {"fecha_actividad": None},
        {"elementos": []},
        {"clase": "REVERSO"},
        {"descripcion": " "},
    ],
)
def test_lotes_mal_formados(client, mundo, como, cambios):
    cuerpo = lote(mundo, ("vol_pf", "BRIGADA_SIMPLE", 1)) | cambios
    assert client.post("/api/movimientos", json=cuerpo, headers=como("mesa")).status_code == 422


def test_ajuste_en_lote_requiere_motivo(client, mundo, como):
    sin_motivo = lote(mundo, ("vol_pf", "AJUSTE_PUNTOS", "2.5"), clase="AJUSTE")
    assert client.post("/api/movimientos", json=sin_motivo, headers=como("mesa")).status_code == 422
    con_motivo = lote(
        mundo, ("vol_pf", "AJUSTE_PUNTOS", "2.5"), clase="AJUSTE", motivo="Corrección"
    )
    respuesta = client.post("/api/movimientos", json=con_motivo, headers=como("mesa"))
    assert respuesta.status_code == 201
    assert respuesta.json()["movimientos"][0]["clase"] == "AJUSTE"


def test_revertir_desde_el_historial(client, mundo, como):
    mesa = como("mesa")
    registro = client.post(
        "/api/movimientos", json=lote(mundo, ("vol_pf", "BRIGADA_DOBLE", 1)), headers=mesa
    ).json()["movimientos"][0]
    reverso = client.post(
        f"/api/movimientos/{registro['id']}/reverso", json={"motivo": "Error"}, headers=mesa
    )
    assert reverso.status_code == 201
    assert reverso.json()["revierte_id"] == registro["id"]
    otra_vez = client.post(
        f"/api/movimientos/{registro['id']}/reverso", json={"motivo": "Error"}, headers=mesa
    )
    assert otra_vez.status_code == 422

    historial = client.get(
        f"/api/integrantes/{mundo.ids['vol_pf']}/movimientos", headers=mesa
    ).json()
    assert historial["total"] == 2
    original = next(m for m in historial["elementos"] if m["id"] == registro["id"])
    assert original["revertido"] is True
    assert original["creado_por_nombre"] == "Ficticio mesa"
    assert original["lote_descripcion"] == "Brigada ficticia"


def test_voluntariado_no_ve_quien_registro(client, mundo, como):
    client.post(
        "/api/movimientos", json=lote(mundo, ("vol_pf", "BRIGADA_SIMPLE", 1)), headers=como("mesa")
    )
    historial = client.get(
        f"/api/integrantes/{mundo.ids['vol_pf']}/movimientos", headers=como("vol_pf")
    ).json()
    assert historial["elementos"][0]["creado_por_nombre"] is None


def importar_corte(session, mundo, o26, **conteos):
    """Simula que vol_pf se cargó desde el archivo del semestre."""
    from decimal import Decimal as D

    from app.models import CorteImportado, Importacion, IntegrantePeriodo

    inscripcion = session.scalars(
        select(IntegrantePeriodo).where(IntegrantePeriodo.integrante_id == mundo.ids["vol_pf"])
    ).one()
    inscripcion_id = inscripcion.id
    importacion = Importacion(
        periodo_id=o26.id,
        commit_sha="ficticio",
        checksum_sha256="0" * 64,
        estado="COMPLETADA",
        filas_leidas=1,
        reporte={},
    )
    session.add(importacion)
    session.flush()
    campos = {
        "inicio_origen": D("16"),
        "debes_origen": D("5.4"),
        "realizados_origen": D("10.6"),
        "simples": 2,
        "dobles": 2,
        "recaudaciones": 3,
        "ausencias_simples": None,
        "dias_fase": 8,
    }
    campos.update(conteos)
    session.add(
        CorteImportado(
            integrante_periodo_id=inscripcion_id,
            importacion_id=importacion.id,
            fila_origen=1,
            **campos,
        )
    )
    session.commit()


def test_expediente_con_periodos_anteriores(client, session, mundo, como, o26):
    importar_corte(session, mundo, o26)
    client.post(
        "/api/movimientos", json=lote(mundo, ("vol_pf", "BRIGADA_SIMPLE", 1)), headers=como("mesa")
    )
    datos = client.get(f"/api/integrantes/{mundo.ids['vol_pf']}", headers=como("vol_pf")).json()
    assert datos["resumen"]["columnas"] == ["Periodos anteriores", "O26"]
    filas = {f["tipo"]: f for f in datos["resumen"]["filas"]}
    assert filas["BRIGADA_SIMPLE"]["valores"] == [2.0, 1.0]
    assert filas["BRIGADA_SIMPLE"]["total"] == 3.0
    assert filas["AUSENCIA_SIMPLE"]["valores"] == [None, 0.0]  # celda vacía en el archivo
    assert filas["FASE_CONTACTO"]["valores"] == [8.0, 0.0]
    assert datos["corte_importado"] == {
        "periodo": "O26",
        "inicio_origen": 16.0,
        "realizados_origen": 10.6,
        "debes_origen": 5.4,
    }
    # Lo del archivo cuenta para el semestre, sin la fase de contacto:
    # 2 × 0.7 + 2 × 1.3 + 3 × 0.2 = 4.6, más la brigada nueva (0.7).
    assert datos["progreso"]["meta_semestre"] == 5.0
    assert datos["progreso"]["puntos_semestre"] == 5.3
    assert datos["progreso"]["semestre_pct"] == 100.0
    assert datos["progreso"]["meta_semestre_cumplida"] is True


def test_quien_debia_menos_tiene_como_meta_lo_que_debia(client, session, mundo, como, o26):
    importar_corte(session, mundo, o26, inicio_origen=3, simples=2, dobles=0, recaudaciones=0)
    progreso = client.get(f"/api/integrantes/{mundo.ids['vol_pf']}", headers=como("mesa")).json()[
        "progreso"
    ]
    assert progreso["meta_semestre"] == 3.0
    assert progreso["puntos_semestre"] == 1.4
    assert progreso["semestre_pct"] == 46.7
    assert progreso["meta_semestre_cumplida"] is False


def test_reverso_y_ausencias_restan_al_semestre(client, mundo, como):
    mesa = como("mesa")
    registro = client.post(
        "/api/movimientos",
        json=lote(mundo, ("vol_pf", "BRIGADA_DOBLE", 2), ("vol_pf", "AUSENCIA_EVENTO", 1)),
        headers=mesa,
    ).json()
    doble = registro["movimientos"][0]["id"]
    client.post(f"/api/movimientos/{doble}/reverso", json={"motivo": "Prueba"}, headers=mesa)
    progreso = client.get(f"/api/integrantes/{mundo.ids['vol_pf']}", headers=mesa).json()[
        "progreso"
    ]
    assert progreso["puntos_semestre"] == -0.2
    assert progreso["semestre_pct"] == 0.0


def test_meta_del_semestre_cumplida_sin_porcentaje(client, mundo, como):
    client.post(
        "/api/movimientos",
        json=lote(mundo, ("vol_pf", "AJUSTE_PUNTOS", 17), clase="AJUSTE", motivo="Prueba"),
        headers=como("mesa"),
    )
    progreso = client.get(f"/api/integrantes/{mundo.ids['vol_pf']}", headers=como("mesa")).json()[
        "progreso"
    ]
    assert progreso["liberacion_pct"] == 100.0
    assert progreso["puntos_semestre"] == 0.0  # los ajustes no cuentan para el semestre
    assert progreso["semestre_pct"] == 100.0  # ya no debe nada
    assert progreso["meta_semestre_cumplida"] is True


def test_catalogos(client, como):
    datos = client.get("/api/catalogos", headers=como("vol_pf")).json()
    assert datos["periodo_abierto"] == "O26"
    pesos = {t["codigo"]: t["puntos_por_unidad"] for t in datos["tipos_movimiento"]}
    assert pesos["BRIGADA_SIMPLE"] == 0.7
    assert pesos["FASE_CONTACTO"] == 0.75
    assert datos["meta_semestre"] == 5.0
    meta = {t["codigo"]: t["cuenta_para_meta"] for t in datos["tipos_movimiento"]}
    assert meta["AUSENCIA_DOBLE"] is True
    assert meta["FASE_CONTACTO"] is False  # en otoño la fase no cuenta
    assert meta["AJUSTE_PUNTOS"] is False


def test_documentacion_disponible(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/api/salud").json() == {"estado": "ok"}
