"""ETL de cuotas históricas (app.etl_cuotas). Todos los datos son ficticios.

El libro se arma en memoria con la estructura del archivo conciliado real.
"""

import copy
import io
from collections.abc import Callable
from datetime import date
from decimal import Decimal

import openpyxl
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.etl_cuotas.carga import aplicar, revisar
from app.etl_cuotas.lectura import HOJAS
from app.models import (
    AjusteFinanciero,
    AplicacionPago,
    CorteImportado,
    CuotaAsignada,
    Importacion,
    Integrante,
    IntegrantePeriodo,
    MovimientoCaja,
    Obligacion,
    Pago,
    Periodo,
    PresupuestoSemestral,
    Rifa,
    RifaParticipacion,
    SaldoHistorico,
    VencimientoCuota,
    saldos_obligaciones,
    saldos_pagos,
)
from app.services.presupuesto import configurar_cuota, proyeccion_cuotas
from app.services.errores import ReglaDeNegocioError

NOMBRES = [f"Persona Cuota {letra}" for letra in "ABCDEFG"]
# tipo, cuota, pagos 1-4, total, ajuste, deuda, a favor, estado
CUOTAS = [
    ("ORDINARIA", 2401, 600, 1801, 0, 0, 2401, 0, 0, 0, "LIQUIDADO"),
    ("ORDINARIA", 2401, 0, 0, 0, 0, 0, 0, 2401, 0, "SIN_PAGO"),
    ("ORDINARIA", 2401, 600, 600, 600, 600, 2400, 1, 0, 0, "LIQUIDADO"),
    ("ULTIMA_BRIGADA", 750, 750, 0, 0, 0, 750, 0, 0, 0, "LIQUIDADO"),
    ("CUOTA_CERO", 0, 0, 0, 0, 0, 0, 0, 0, 0, "CUOTA_CERO"),
    ("ORDINARIA", 2401, 0, 600, 600, 0, 1200, 0, 1201, 0, "PARCIAL"),
]
CONTROL = {
    "Periodo": "O26 (Otoño 2026)",
    "Integrantes en padrón oficial": 7,
    "Integrantes incluidos en carga financiera": 6,
    "Excluidos de carga financiera por falta de registro": 1,
    "Cuota ordinaria oficial": 2401,
    "Cuotas especiales de última brigada": 1,
    "Cuotas cero": 1,
    "Cuotas asignadas totales": 10354,
    "Pagos conciliados totales": 6751,
    "Ajuste de liquidación (no efectivo)": 1,
    "Deuda pendiente total": 3602,
    "Saldo a favor histórico fuera del padrón": 120,
    "Privacidad": "Datos ficticios",
}


def _hojas() -> dict[str, list[list]]:
    saldos = [list(HOJAS["saldos_cuotas"])]
    for fila, (nombre, c) in enumerate(zip(NOMBRES, CUOTAS, strict=False), start=1):
        saldos.append(
            ["O26", fila, nombre, "Saucillo", "DIA", "VOLUNTARIADO", *c,
             nombre, "Saucillo", "DIA", fila + 100, c[6], c[8], "ficticio"]
        )  # fmt: skip
    return {
        "saldos_cuotas": saldos,
        "saldo_historico": [
            list(HOJAS["saldo_historico"]),
            ["O26", "Persona Fuera Del Padron", "Plomosas", "FAP", 2401, 2521, 120, 40,
             "FUERA_PADRON_O26", "Antecedente ficticio"],
        ],  # fmt: skip
        "excluidos_demo": [
            list(HOJAS["excluidos_demo"]),
            ["O26", 7, NOMBRES[6], "Saucillo", "DIA", "SIN_REGISTRO_DE_PAGO", "Excluir"],
        ],
        "control_importacion": [list(HOJAS["control_importacion"]), *map(list, CONTROL.items())],
    }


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


def _cambiar(hoja: str, fila: int, columna: str, valor) -> dict[str, list[list]]:
    hojas = copy.deepcopy(_hojas())
    indice = hojas[hoja][0].index(columna)
    hojas[hoja][fila - 1][indice] = valor
    return hojas


@pytest.fixture
def semestre(session: Session, o26: Periodo, crear: Callable[[str], Integrante]):
    """Padrón ficticio de 7 personas (carga de puntos) y presupuesto de O26 a $2,401."""
    importacion = Importacion(
        periodo_id=o26.id, tipo="PUNTOS", commit_sha="prueba", checksum_sha256="1" * 64,
        estado="COMPLETADA", filas_leidas=7, reporte={},
    )  # fmt: skip
    session.add(importacion)
    session.flush()
    personas = [crear(nombre) for nombre in NOMBRES]
    for fila, persona in enumerate(personas, start=1):
        inscripcion = session.scalars(
            select(IntegrantePeriodo.id).where(IntegrantePeriodo.integrante_id == persona.id)
        ).one()
        session.add(
            CorteImportado(
                integrante_periodo_id=inscripcion, importacion_id=importacion.id,
                fila_origen=fila, inicio_origen=0, debes_origen=0, realizados_origen=0,
            )  # fmt: skip
        )
    presupuesto = PresupuestoSemestral(
        periodo_id=o26.id, cuota_total=Decimal("2401"), num_parcialidades=4,
        cupo_minimo=6, capacidad_habitual=13,
    )  # fmt: skip
    session.add(presupuesto)
    session.flush()
    fechas = [date(2026, 8, 31), date(2026, 9, 21), date(2026, 10, 12), date(2026, 11, 2)]
    for n, (fecha, monto) in enumerate(zip(fechas, ["600", "600", "600", "601"], strict=True), 1):
        session.add(VencimientoCuota(periodo_id=o26.id, numero=n, fecha_limite=fecha,
                                     monto=Decimal(monto)))  # fmt: skip
    session.add(Rifa(periodo_id=o26.id, codigo="R01", nombre="Rifa ficticia",
                     boletos_por_integrante=4, precio_boleto=Decimal("50")))  # fmt: skip
    session.flush()
    return personas


def _contar(session: Session, modelo) -> int:
    return session.scalar(select(func.count()).select_from(modelo))


def _errores(session: Session, hojas, **opciones) -> str:
    revision = revisar(session, _xlsx(hojas), rifas="cumplidas", **opciones)
    assert not revision.valida
    return " | ".join(revision.errores)


# --------------------------------------------------------------- Revisión y carga


def test_revision_no_escribe_y_cuadra(session: Session, semestre):
    revision = revisar(session, _xlsx(_hojas()), rifas="cumplidas")
    assert revision.valida, revision.errores
    assert revision.totales["cuotas_asignadas"] == Decimal("10354")
    assert revision.totales["deuda_pendiente"] == Decimal("3602")
    assert revision.estados == {"CUOTA_CERO": 1, "LIQUIDADO": 3, "PARCIAL": 1, "SIN_PAGO": 1}
    assert revision.excluidos == [7]
    assert _contar(session, CuotaAsignada) == 0
    assert _contar(session, Importacion) == 1  # solo la de puntos
    # El reporte que se guarda no lleva nombres.
    assert not any(n in str(revision.reporte()) for n in [*NOMBRES, "Fuera Del Padron"])


def test_carga_completa(session: Session, semestre, o26):
    revision = revisar(session, _xlsx(_hojas()), rifas="cumplidas")
    importacion = aplicar(session, revision, origen="prueba")
    session.flush()
    session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))  # las reglas diferidas pasan

    assert _contar(session, CuotaAsignada) == 6
    assert _contar(session, Obligacion) == 4 * 4 + 1  # cuatro ordinarias y una especial
    assert _contar(session, Pago) == 9
    assert _contar(session, AplicacionPago) == 11
    assert _contar(session, AjusteFinanciero) == 1
    assert _contar(session, SaldoHistorico) == 1
    assert _contar(session, RifaParticipacion) == 6
    assert _contar(session, MovimientoCaja) == 0  # la historia no toca la caja

    pendiente = session.scalar(select(func.sum(saldos_obligaciones.c.pendiente)))
    assert pendiente == Decimal("3602")
    a_favor = session.scalar(select(func.sum(saldos_pagos.c.disponible)))
    assert a_favor == 0
    # Los pagos son históricos: sin fecha, recibidos en O26.
    assert set(session.execute(select(Pago.origen, Pago.fecha, Pago.periodo_recepcion_id))) == {
        ("HISTORICO", None, o26.id)
    }
    ajuste = session.scalars(select(AjusteFinanciero)).one()
    assert (ajuste.tipo, ajuste.monto, ajuste.saldo_anterior, ajuste.saldo_posterior) == (
        "REDONDEO", Decimal("-1"), Decimal("1"), Decimal("0"),
    )  # fmt: skip
    # Nadie de los excluidos recibe obligaciones; la persona fuera del padrón tampoco.
    excluida = semestre[6].id
    assert session.scalar(select(Obligacion.id).where(Obligacion.integrante_id == excluida)) is None
    assert session.scalars(select(SaldoHistorico.integrante_id)).one() is None
    # El compromiso de rifa se cumple sin crear ingresos ni adeudos.
    assert set(session.scalars(select(RifaParticipacion.estado))) == {"CUMPLIDO"}
    assert importacion.reporte["resultado"] == "NUEVO"


def test_especial_y_cero(session: Session, semestre):
    aplicar(session, revisar(session, _xlsx(_hojas()), rifas="sin"), origen="prueba")
    session.flush()
    especial = session.scalars(
        select(Obligacion).where(Obligacion.integrante_id == semestre[3].id)
    ).one()
    assert (especial.monto, especial.fecha_vencimiento) == (Decimal("750"), date(2026, 11, 2))
    cero = session.scalars(
        select(CuotaAsignada).where(CuotaAsignada.integrante_id == semestre[4].id)
    ).one()
    assert cero.tipo == "CUOTA_CERO" and cero.monto == 0
    assert session.scalar(
        select(func.count()).select_from(Obligacion).where(Obligacion.integrante_id == semestre[4].id)
    ) == 0  # fmt: skip
    assert _contar(session, RifaParticipacion) == 0  # --sin-rifas


def test_repetir_no_duplica_y_otro_archivo_se_rechaza(session: Session, semestre):
    datos = _xlsx(_hojas())
    aplicar(session, revisar(session, datos, rifas="cumplidas"), origen="prueba")
    session.flush()
    otra = revisar(session, datos, rifas="cumplidas")
    assert otra.valida and otra.resultado == "SIN_CAMBIOS"
    assert aplicar(session, otra, origen="prueba") is None
    assert _contar(session, CuotaAsignada) == 6
    distinto = _cambiar("control_importacion", 14, "Valor / instrucción", "Otro texto")
    assert "ya tiene una carga de cuotas" in _errores(session, distinto)


def test_desactivar_no_cambia_lo_cargado(session: Session, semestre, o26):
    aplicar(session, revisar(session, _xlsx(_hojas()), rifas="sin"), origen="prueba")
    session.flush()
    antes = proyeccion_cuotas(session, o26.id)
    assert antes["ingreso_esperado_cuotas"] == Decimal("10354")
    semestre[1].activo = False  # quien no pagó deja de participar
    session.flush()
    despues = proyeccion_cuotas(session, o26.id)
    # El adeudo se conserva, pero ya no es ingreso esperado.
    assert despues["ingreso_esperado_cuotas"] == Decimal("10354") - 2401
    assert despues["cuotas_de_inactivos_excluidas"] == 1
    pendiente = session.scalar(
        select(func.sum(saldos_obligaciones.c.pendiente)).where(
            saldos_obligaciones.c.integrante_id == semestre[1].id
        )
    )
    assert pendiente == Decimal("2401")


# ------------------------------------------------------------------- Errores


@pytest.mark.parametrize(
    ("hojas", "mensaje"),
    [
        (_cambiar("saldos_cuotas", 2, "pago_2", 1000), "no suman total_pagado"),
        (_cambiar("saldos_cuotas", 3, "estado", "PARCIAL"), "debería ser SIN_PAGO"),
        (_cambiar("saldos_cuotas", 4, "ajuste_liquidacion", 5), "pasa de $1.00"),
        (_cambiar("saldos_cuotas", 2, "fila_padron", 9), "no está en el padrón"),
        (_cambiar("saldos_cuotas", 2, "nombre", "Otra Persona"), "(nombre)"),
        (_cambiar("saldos_cuotas", 2, "rol", "MESA"), "(rol)"),
        (_cambiar("saldos_cuotas", 2, "periodo", "P26"), "un solo periodo"),
        (_cambiar("excluidos_demo", 2, "fila_padron", 2), "ya aparece"),
        (_cambiar("control_importacion", 9, "Valor / instrucción", 9000), "Cuotas asignadas"),
    ],
)
def test_errores(session: Session, semestre, hojas, mensaje):
    errores = _errores(session, hojas)
    assert mensaje in errores
    assert not any(n in errores for n in NOMBRES)  # los errores no muestran nombres


def test_toda_fila_del_padron_se_decide(session: Session, semestre):
    hojas = _hojas()
    hojas["excluidos_demo"] = hojas["excluidos_demo"][:1]
    assert "ni en saldos_cuotas ni en excluidos_demo: 7" in _errores(session, hojas)


def test_cuota_del_semestre_distinta(session: Session, semestre):
    session.scalars(select(PresupuestoSemestral)).one().cuota_total = Decimal("2800")
    session.flush()
    assert "parcialidades del semestre no suman" in _errores(session, _hojas())


def test_rifas_se_deciden_explicitamente(session: Session, semestre):
    revision = revisar(session, _xlsx(_hojas()))
    assert any("--rifas-cumplidas" in e for e in revision.errores)


def test_contrato_de_hojas(session: Session, semestre):
    hojas = _hojas()
    del hojas["excluidos_demo"]
    assert "Falta la hoja «excluidos_demo»" in _errores(session, hojas)


# ------------------------------------------------------------- Configurar cuota


FECHAS = [date(2026, 8, 31), date(2026, 9, 21), date(2026, 10, 12), date(2026, 11, 2)]


def _parcialidades(*montos: str, fechas: list[date] = FECHAS) -> list[tuple[date, Decimal]]:
    return list(zip(fechas, (Decimal(m) for m in montos), strict=True))


def _vigentes(session: Session, periodo_id: int) -> list[tuple[int, date, Decimal]]:
    return session.execute(
        select(VencimientoCuota.numero, VencimientoCuota.fecha_limite, VencimientoCuota.monto)
        .where(VencimientoCuota.periodo_id == periodo_id, VencimientoCuota.reemplazado_en.is_(None))
        .order_by(VencimientoCuota.numero)
    ).all()


def test_configurar_cuota_versiona_las_parcialidades(session: Session, semestre, o26):
    resultado = configurar_cuota(
        session, "O26", Decimal("2600"), _parcialidades("650", "650", "650", "650"),
        usuario_id=None,
    )
    p = session.scalars(select(PresupuestoSemestral)).one()
    assert (p.cuota_total, p.version) == (Decimal("2600"), 2)
    assert resultado.revision is None  # en borrador no hay revisión
    assert {m for _, _, m in _vigentes(session, o26.id)} == {Decimal("650")}
    # Las versiones anteriores se conservan, marcadas como reemplazadas.
    assert _contar(session, VencimientoCuota) == 8

    # Cambiar el número de parcialidades: la cuarta queda reemplazada sin sustituta.
    configurar_cuota(
        session, "O26", Decimal("2400"), _parcialidades("800", "800", "800", fechas=FECHAS[:3]),
        usuario_id=None,
    )
    assert [n for n, _, _ in _vigentes(session, o26.id)] == [1, 2, 3]
    assert p.num_parcialidades == 3

    with pytest.raises(ReglaDeNegocioError, match="suman"):
        configurar_cuota(session, "O26", Decimal("2401"), _parcialidades("600", "600", "600", "600"),
                         usuario_id=None)
    with pytest.raises(ReglaDeNegocioError, match="en orden"):
        configurar_cuota(session, "O26", Decimal("2401"),
                         _parcialidades("1000", "1401", fechas=[FECHAS[1], FECHAS[0]]),
                         usuario_id=None)


def test_configurar_cuota_despues_de_cargar_no_toca_obligaciones(session: Session, semestre, o26):
    aplicar(session, revisar(session, _xlsx(_hojas()), rifas="sin"), origen="prueba")
    session.flush()
    nuevas = _parcialidades("600", "600", "600", "600")
    with pytest.raises(ReglaDeNegocioError, match="motivo"):
        configurar_cuota(session, "O26", Decimal("2400"), nuevas, usuario_id=None)
    obligaciones = session.execute(select(Obligacion.id, Obligacion.monto).order_by(Obligacion.id)).all()
    resultado = configurar_cuota(
        session, "O26", Decimal("2400"), nuevas, motivo="Ajuste de prueba", usuario_id=None
    )
    assert resultado.datos["obligaciones_existentes"] == len(obligaciones)
    assert any("ajuste" in a for a in resultado.advertencias)
    assert session.execute(select(Obligacion.id, Obligacion.monto).order_by(Obligacion.id)).all() == obligaciones
    assert _contar(session, CuotaAsignada) == 6
