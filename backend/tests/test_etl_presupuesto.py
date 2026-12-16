"""ETL del presupuesto. El libro se arma en memoria con la configuración demo de O26
(docs/presupuesto/formato_carga.md) con cifras sintéticas; no contiene personas ni datos
reales."""

import copy
import io
from datetime import UTC, date, datetime
from decimal import Decimal

import openpyxl
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.etl_presupuesto.carga import aplicar, registrar_fallida, revisar
from app.models import (
    Auditoria,
    Comunidad,
    Fondo,
    FondoPeriodo,
    FondoResponsable,
    GastoOperativoConfig,
    Importacion,
    Microproyecto,
    PlanTransporte,
    PresupuestoSemestral,
    Rifa,
    TarifaTransporte,
    VencimientoCuota,
)
from app.models.enums import CodigoRol
from app.services.integrantes import cambiar_rol, crear_integrante

F = "fuente demo"
HOJAS = {
    "semestres": [
        ["periodo", "nombre", "moneda", "cuota_total", "num_parcialidades", "saldo_inicial_mxn",
         "cupo_minimo_demo", "capacidad_habitual", "fase_habilitada", "naturaleza", "fuente"],
        ["2026-O", "Otoño 2026 (demo)", "MXN", 2800, 4, None, 6, 13, False, "demo", F],
    ],
    "tarifas_transporte": [
        ["periodo", "comunidad", "tipo_brigada", "plazas", "costo_unitario_mxn", "incluye_iva", "fuente"],
        *[["2026-O", c, t, p, m, True, F] for c, t, p, m in [
            ("Saucillo", "simple", 13, 5000), ("Saucillo", "doble", 13, 8000),
            ("Plomosas", "simple", 13, 5000), ("Plomosas", "doble", 13, 8000),
            ("Huehuetilla", "simple", 13, 5500), ("Huehuetilla", "doble", 13, 9000),
            ("Saucillo", "simple", 16, 5600), ("Saucillo", "doble", 16, 8800),
            ("Plomosas", "simple", 16, 5600), ("Plomosas", "doble", 16, 8800),
            ("Huehuetilla", "simple", 16, 6200), ("Huehuetilla", "doble", 16, 9800),
        ]],
    ],
    "plan_transporte": [
        ["periodo", "comunidad", "tipo_brigada", "plazas", "cantidad_planeada", "fuente"],
        *[["2026-O", c, t, 13, n, F] for c in ("Saucillo", "Plomosas", "Huehuetilla")
          for t, n in (("simple", 4), ("doble", 3))],
    ],
    "vencimientos_cuotas": [
        ["periodo", "numero_parcialidad", "fecha_limite", "monto_mxn", "fuente"],
        ["2026-O", 1, date(2026, 8, 31), 700, F],
        ["2026-O", 2, date(2026, 9, 21), 700, F],
        ["2026-O", 3, date(2026, 10, 12), 700, F],
        ["2026-O", 4, date(2026, 11, 2), 700, F],
    ],
    "rifas": [
        ["periodo", "codigo_rifa", "nombre", "boletos_por_integrante", "precio_boleto_mxn",
         "fecha_anuncio", "fecha_limite", "fecha_rifa", "fuente"],
        ["2026-O", "R01", "Rifa semestral", 4, 50, None, None, None, F],
    ],
    "fondos": [
        ["periodo", "comunidad", "tipo_fondo", "microproyecto", "asignacion_nueva_mxn",
         "saldo_arrastre_mxn", "fuente"],
        *[["2026-O", c, "general", None, 4000, None, F]
          for c in ("Saucillo", "Plomosas", "Huehuetilla")],
        *[["2026-O", c, "microproyecto", mp, 2000, None, F] for c, mps in (
            ("Saucillo", ("PDC", "DIA", "TFE")), ("Plomosas", ("PDC", "DIA", "TFE", "FAP")),
            ("Huehuetilla", ("PDC", "FAP", "TFE"))) for mp in mps],
    ],
    "gastos_operativos": [
        ["periodo", "codigo_concepto", "concepto", "periodicidad", "costo_unitario_mxn",
         "cantidad_semestre", "fuente"],
        ["2026-O", "WEB", "Página web", "anual", 2000, 0.5, F],
        ["2026-O", "STORAGE", "Google Storage", "anual", 400, 0.5, F],
        ["2026-O", "PLAY", "Google Play", "anual", 360, 0.5, F],
        ["2026-O", "WORKSPACE", "Google Workspace", "mensual", 1234.56, 6, F],
        ["2026-O", "MAIL", "Mail.org", "mensual", 800, 6, F],
    ],
    # Referencia de otro semestre: debe ignorarse.
    "ref_calendario_primavera": [
        ["periodo_origen", "fin_semana_codigo", "comunidad", "tipo_brigada", "fecha_inicio"],
        ["2026-P", "P26-B01", "Saucillo", "simple", date(2026, 2, 1)],
    ],
}  # fmt: skip


def _xlsx(hojas: dict[str, list[list]]) -> bytes:
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    for nombre, filas in hojas.items():
        hoja = libro.create_sheet(nombre)
        for fila in filas:
            hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _libro(**cambios) -> dict[str, list[list]]:
    hojas = copy.deepcopy(HOJAS)
    hojas.update(cambios)
    return hojas


def _con(hoja: str, fila: int, columna: str, valor) -> dict[str, list[list]]:
    """Copia del libro con una celda cambiada (fila 1 = primer renglón de datos)."""
    hojas = copy.deepcopy(HOJAS)
    hojas[hoja][fila][hojas[hoja][0].index(columna)] = valor
    return hojas


def _cargar(session: Session, hojas=None, **opciones):
    revision = revisar(session, _xlsx(hojas or HOJAS), **opciones)
    assert revision.valida, revision.errores
    importacion = aplicar(session, revision, origen="prueba")
    session.flush()
    return revision, importacion


def _contar(session: Session, modelo) -> int:
    return session.scalar(select(func.count()).select_from(modelo))


def _errores(session: Session, hojas) -> str:
    revision = revisar(session, _xlsx(hojas))
    assert not revision.valida
    return " | ".join(revision.errores)


# ------------------------------------------------------------------ Revisión (dry-run)


def test_revision_cuenta_reconcilia_y_no_escribe(session: Session):
    revision = revisar(session, _xlsx(HOJAS))
    assert revision.valida, revision.errores
    assert revision.periodo_codigo == "O26"
    assert revision.conteos == {
        "semestres": 1, "tarifas_transporte": 12, "plan_transporte": 6,
        "vencimientos_cuotas": 4, "rifas": 1, "fondos": 13, "gastos_operativos": 5,
    }  # fmt: skip
    assert revision.ignoradas == ["ref_calendario_primavera"]
    r = revision.reconciliacion
    assert r["transporte_simple"] == Decimal("62000.00")
    assert r["transporte_doble"] == Decimal("75000.00")
    assert r["transporte_simple"] + r["transporte_doble"] == Decimal("137000.00")
    assert r["operacion"] == Decimal("13587.36")
    assert r["fondos_generales"] == Decimal("12000.00")
    assert r["fondos_microproyecto"] == Decimal("20000.00")
    assert r["total_planeado"] == Decimal("182587.36")
    assert r["ingreso_objetivo_por_integrante"] == Decimal("3000.00")
    assert revision.resultado == "NUEVO"
    avisos = " | ".join(revision.advertencias)
    assert "«Huehuetilla» se interpretó como «Huehuetlilla»" in avisos
    assert "Saldo inicial desconocido" in avisos
    assert "fechas por definir" in avisos
    assert _contar(session, PresupuestoSemestral) == 0
    assert _contar(session, Importacion) == 0


def test_carga_completa(session: Session, o26):
    revision, importacion = _cargar(session)
    assert importacion.tipo == "PRESUPUESTO" and importacion.estado == "COMPLETADA"
    assert importacion.reporte["reconciliacion"]["total_planeado"] == "182587.36"
    assert importacion.reporte["procedencia"]["fondos"]["2"] == F

    p = session.scalars(select(PresupuestoSemestral)).one()
    assert (p.periodo_id, p.estado, p.cuota_total, p.cupo_minimo) == (
        o26.id, "BORRADOR", Decimal("2800.00"), 6,
    )
    assert p.importacion_id == importacion.id
    conteos = {m.__tablename__: _contar(session, m) for m in (
        VencimientoCuota, TarifaTransporte, PlanTransporte, Rifa, Fondo, FondoPeriodo,
        GastoOperativoConfig,
    )}  # fmt: skip
    assert conteos == {
        "vencimientos_cuota": 4, "tarifas_transporte": 12, "plan_transporte": 6, "rifas": 1,
        "fondos": 13, "fondos_periodo": 13, "gastos_operativos_config": 5,
    }  # fmt: skip
    generales = session.scalar(
        select(func.sum(FondoPeriodo.asignacion_nueva))
        .join(Fondo, Fondo.id == FondoPeriodo.fondo_id)
        .where(Fondo.microproyecto_id.is_(None))
    )
    assert generales == Decimal("12000.00")
    # Nada de dinero: ni saldo inicial ni arrastres inventados.
    assert session.scalar(select(func.count()).where(FondoPeriodo.arrastre_confirmado.is_not(None))) == 0
    huehue = session.scalars(select(Comunidad.id).where(Comunidad.nombre == "Huehuetlilla")).one()
    assert session.scalar(select(func.count()).where(Fondo.comunidad_id == huehue)) == 4


def test_repetir_el_mismo_archivo_no_duplica(session: Session):
    _cargar(session)
    revision, importacion = _cargar(session)
    assert revision.resultado == "SIN_CAMBIOS"
    assert _contar(session, Fondo) == 13 and _contar(session, TarifaTransporte) == 12
    assert _contar(session, Importacion) == 2  # Queda constancia de las dos ejecuciones.
    assert importacion.reporte["resultado"] == "SIN_CAMBIOS"


def test_cambios_en_borrador_piden_confirmacion_y_se_auditan(session: Session):
    _cargar(session)
    cambiado = _con("tarifas_transporte", 1, "costo_unitario_mxn", 5100)
    cambiado["plan_transporte"][1][4] = 3
    texto = _errores(session, cambiado)
    assert "vuelve a ejecutar con --actualizar" in texto

    revision, _ = _cargar(session, cambiado, actualizar=True)
    assert revision.resultado == "ACTUALIZADO" and len(revision.cambios) == 2
    saucillo = session.scalars(select(Comunidad.id).where(Comunidad.nombre == "Saucillo")).one()
    versiones = session.execute(
        select(TarifaTransporte.version, TarifaTransporte.monto, TarifaTransporte.reemplazada_en)
        .where(TarifaTransporte.comunidad_id == saucillo, TarifaTransporte.tipo_brigada == "SIMPLE",
               TarifaTransporte.plazas == 13)
        .order_by(TarifaTransporte.version)
    ).all()
    assert [(v, m) for v, m, _ in versiones] == [(1, Decimal("5000.00")), (2, Decimal("5100.00"))]
    assert versiones[0][2] is not None and versiones[1][2] is None
    plan = session.scalars(
        select(PlanTransporte).where(PlanTransporte.comunidad_id == saucillo,
                                     PlanTransporte.tipo_brigada == "SIMPLE")
    ).one()
    assert (plan.cantidad, plan.version) == (3, 2)
    acciones = session.scalars(select(Auditoria.accion).where(Auditoria.entidad.in_(
        ["tarifas_transporte", "plan_transporte"]))).all()
    assert sorted(acciones) == ["ACTUALIZAR", "REEMPLAZAR"]


def test_el_etl_no_quita_filas(session: Session):
    _cargar(session)
    sin_mail = _libro(gastos_operativos=HOJAS["gastos_operativos"][:-1])
    assert "el ETL no quita filas" in _errores(session, sin_mail)


def test_presupuesto_aprobado_no_se_toca(session: Session):
    _cargar(session)
    presupuesto = session.scalars(select(PresupuestoSemestral)).one()
    presupuesto.estado = "APROBADO"
    presupuesto.aprobado_en = datetime.now(UTC)
    session.flush()
    revision = revisar(session, _xlsx(HOJAS), actualizar=True)
    assert any("APROBADO" in e for e in revision.errores)


# ------------------------------------------------------------------ Errores


@pytest.mark.parametrize(
    ("hojas", "mensaje"),
    [
        (_con("fondos", 4, "microproyecto", "FAP"), "FAP no existe en Saucillo"),
        (_con("fondos", 4, "microproyecto", "XYZ"), "el microproyecto «XYZ» no existe"),
        (_con("tarifas_transporte", 1, "comunidad", "Atlantis"), "la comunidad «Atlantis» no existe"),
        (_libro(tarifas_transporte=[HOJAS["tarifas_transporte"][0], *HOJAS["tarifas_transporte"][2:]]),
         "no hay tarifa para Saucillo simple de 13 plazas"),
        (_con("tarifas_transporte", 2, "tipo_brigada", "simple"), "repite la fila 2"),
        (_con("tarifas_transporte", 1, "costo_unitario_mxn", "abc"), "«abc» no es un número"),
        (_con("tarifas_transporte", 1, "costo_unitario_mxn", -5), "no puede ser negativo"),
        (_con("tarifas_transporte", 1, "plazas", 14), "debe ser 13 o 16"),
        (_con("gastos_operativos", 4, "costo_unitario_mxn", 1234.561), "más de 2 decimales"),
        (_con("vencimientos_cuotas", 2, "fecha_limite", date(2026, 8, 1)), "orden ascendente"),
        (_con("vencimientos_cuotas", 4, "monto_mxn", 600), "suman 2700.00"),
        (_con("vencimientos_cuotas", 1, "fecha_limite", "31/08/2026"), "no es una fecha"),
        (_libro(rifas=[HOJAS["rifas"][0],
                       ["2026-O", "R01", "Rifa", 4, 50, date(2026, 10, 1), date(2026, 9, 1), None, F]]),
         "las fechas deben ir en orden"),
        (_con("fondos", 1, "microproyecto", "PDC"), "un fondo general no lleva microproyecto"),
        (_con("semestres", 1, "periodo", "2031-O"), "El periodo O31 no existe"),
        (_con("semestres", 1, "moneda", "USD"), "solo se admite MXN"),
        (_con("rifas", 1, "periodo", "2026-P"), "no es el de semestres"),
    ],
)
def test_errores_de_validacion(session: Session, hojas, mensaje):
    assert mensaje in _errores(session, hojas)
    assert _contar(session, PresupuestoSemestral) == 0


def test_contrato_de_hojas_y_columnas(session: Session):
    sin_hoja = _libro()
    del sin_hoja["rifas"]
    assert "Falta la hoja «rifas»" in _errores(session, sin_hoja)
    assert "Hoja inesperada: «extra»" in _errores(session, _libro(extra=[["a"], [1]]))
    columnas = copy.deepcopy(HOJAS)
    columnas["rifas"][0][2] = "titulo"
    texto = _errores(session, columnas)
    assert "faltan columnas: nombre" in texto and "columnas inesperadas: titulo" in texto


def test_una_carga_fallida_queda_registrada(session: Session):
    revision = revisar(session, _xlsx(_con("vencimientos_cuotas", 4, "monto_mxn", 600)))
    registrar_fallida(session, revision, origen="prueba", motivo="La revisión encontró errores")
    session.flush()
    fallida = session.scalars(select(Importacion)).one()
    assert (fallida.tipo, fallida.estado) == ("PRESUPUESTO", "FALLIDA")
    assert _contar(session, PresupuestoSemestral) == 0


# ------------------------------------------------------------------ Responsables iniciales


def _persona(session: Session, o26, nombre: str, comunidad: str, mp: str, rol: CodigoRol) -> int:
    integrante = crear_integrante(
        session,
        nombre=nombre,
        comunidad_id=session.scalars(select(Comunidad.id).where(Comunidad.nombre == comunidad)).one(),
        microproyecto_id=session.scalars(select(Microproyecto.id).where(Microproyecto.codigo == mp)).one(),
        periodo_id=o26.id,
        fecha_ingreso=date(2026, 8, 10),
        usuario_id=None,
    )
    if rol != CodigoRol.VOLUNTARIADO:
        cambiar_rol(session, integrante.id, rol, usuario_id=None)
    return integrante.id


def test_responsables_iniciales_desde_los_cargos(session: Session, o26):
    coord = _persona(session, o26, "Ficticia Coord", "Plomosas", "DIA", CodigoRol.COORDINADOR)
    fap = _persona(session, o26, "Ficticia FAP", "Huehuetlilla", "FAP", CodigoRol.COORDINADOR_FAP)
    com = _persona(session, o26, "Ficticia Com", "Saucillo", "PDC", CodigoRol.COORDINADOR_COMUNIDAD)
    raro = _persona(session, o26, "Ficticia Rara", "Saucillo", "FAP", CodigoRol.VOLUNTARIADO)

    revision, _ = _cargar(session)
    asignados = {
        (revision.etiqueta_fondo((f.comunidad_id, f.microproyecto_id)), r.integrante_id)
        for f, r in session.execute(
            select(Fondo, FondoResponsable).join(FondoResponsable, FondoResponsable.fondo_id == Fondo.id)
        )
    }
    assert asignados == {
        ("Plomosas DIA", coord), ("Huehuetlilla FAP", fap), ("Saucillo general", com),
    }
    avisos = " | ".join(revision.advertencias)
    assert f"integrantes {raro}" in avisos  # Datos que no cuadran: se reportan, no se tocan.
    assert "Fondo Plomosas general sin responsable" in avisos

    # Si Mesa retira a alguien, el ETL no lo vuelve a asignar.
    responsable = session.scalars(
        select(FondoResponsable).where(FondoResponsable.integrante_id == coord)
    ).one()
    responsable.hasta = datetime.now(UTC)
    session.flush()
    revision, _ = _cargar(session)
    assert revision.responsables == []
    assert _contar(session, FondoResponsable) == 3
