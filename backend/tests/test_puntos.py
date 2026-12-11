from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from app.models import (
    Auditoria,
    CorteImportado,
    Importacion,
    Periodo,
    ReglaPuntuacion,
    TipoMovimiento,
    saldos_puntos,
)
from app.models.enums import CodigoTipo as T
from app.models.enums import OrigenSaldo
from app.services.errores import ReglaDeNegocioError
from app.services.periodos import inscribir, trasladar_saldos
from app.services.puntuacion import ajustar, registrar_actividad, revertir

FECHA = date(2026, 9, 12)


def pendientes(session, inscripcion_id):
    return session.scalars(
        select(saldos_puntos.c.puntos_pendientes).where(
            saldos_puntos.c.integrante_periodo_id == inscripcion_id
        )
    ).one()


def crear_p27(session, o26, meta=D("11")):
    p27 = Periodo(temporada="P", anio=2027, meta_semestre=meta)
    session.add(p27)
    session.flush()
    fase = session.scalar(select(TipoMovimiento.id).where(TipoMovimiento.codigo == T.FASE_CONTACTO))
    for regla in session.scalars(
        select(ReglaPuntuacion).where(ReglaPuntuacion.periodo_id == o26.id)
    ).all():
        session.add(
            ReglaPuntuacion(
                periodo_id=p27.id,
                tipo_id=regla.tipo_id,
                puntos_por_unidad=regla.puntos_por_unidad,
                cantidad_maxima=regla.cantidad_maxima,
                # En primavera también cuenta la fase de contacto.
                cuenta_para_meta=regla.cuenta_para_meta or regla.tipo_id == fase,
            )
        )
    session.flush()
    return p27


def test_nuevo_ingreso_empieza_con_16(session, inscripcion):
    assert inscripcion.origen == OrigenSaldo.NUEVO
    assert pendientes(session, inscripcion.id) == D("16")


@pytest.mark.parametrize(
    ("tipo", "cantidad", "esperado"),
    [
        (T.BRIGADA_SIMPLE, 1, "15.30"),
        (T.BRIGADA_DOBLE, 1, "14.70"),
        (T.EVENTO_RECAUDACION, 1, "15.80"),
        (T.AUSENCIA_SIMPLE, 1, "16.70"),
        (T.AUSENCIA_DOBLE, 1, "17.30"),
        (T.AUSENCIA_EVENTO, 1, "16.20"),
        (T.FASE_CONTACTO, 5, "12.25"),
        (T.FASE_CONTACTO, 8, "10.00"),
    ],
)
def test_cada_actividad_usa_su_peso(session, inscripcion, usuario, tipo, cantidad, esperado):
    registrar_actividad(
        session, inscripcion.id, tipo, cantidad, fecha=FECHA, usuario_id=usuario.id
    )
    assert pendientes(session, inscripcion.id) == D(esperado)


@pytest.mark.parametrize(
    ("tipo", "esperado"), [(T.BRIGADA_SIMPLE, "0.30"), (T.AUSENCIA_SIMPLE, "1.70")]
)
def test_ejemplo_con_un_punto_pendiente(session, inscripcion, usuario, tipo, esperado):
    ajustar(
        session,
        inscripcion.id,
        T.AJUSTE_PUNTOS,
        D("15"),
        motivo="Preparar ejemplo",
        usuario_id=usuario.id,
    )
    registrar_actividad(session, inscripcion.id, tipo, 1, fecha=FECHA, usuario_id=usuario.id)
    assert pendientes(session, inscripcion.id) == D(esperado)


def test_el_saldo_puede_ser_negativo(session, inscripcion, usuario):
    ajustar(
        session,
        inscripcion.id,
        T.AJUSTE_PUNTOS,
        D("18.25"),
        motivo="Prueba",
        usuario_id=usuario.id,
    )
    assert pendientes(session, inscripcion.id) == D("-2.25")


def test_reverso_restaura_el_saldo_y_solo_se_hace_una_vez(session, inscripcion, usuario):
    original = registrar_actividad(
        session, inscripcion.id, T.BRIGADA_DOBLE, 1, fecha=FECHA, usuario_id=usuario.id
    )
    reverso = revertir(session, original.id, motivo="Captura duplicada", usuario_id=usuario.id)
    assert pendientes(session, inscripcion.id) == D("16")
    with pytest.raises(ReglaDeNegocioError, match="ya fue revertido"):
        revertir(session, original.id, motivo="Otra vez", usuario_id=usuario.id)
    with pytest.raises(ReglaDeNegocioError, match="no se puede revertir"):
        revertir(session, reverso.id, motivo="Otra vez", usuario_id=usuario.id)


def test_fase_no_supera_ocho_dias(session, inscripcion, usuario):
    def fase(dias):
        return registrar_actividad(
            session, inscripcion.id, T.FASE_CONTACTO, dias, fecha=FECHA, usuario_id=usuario.id
        )

    primera = fase(5)
    fase(3)
    with pytest.raises(ReglaDeNegocioError, match="máximo anual de 8"):
        fase(1)
    revertir(session, primera.id, motivo="Días incorrectos", usuario_id=usuario.id)
    fase(4)
    assert pendientes(session, inscripcion.id) == D("10.75")  # 7 días netos


def test_revertir_un_ajuste_tampoco_supera_el_maximo(session, inscripcion, usuario):
    def fase(dias):
        registrar_actividad(
            session, inscripcion.id, T.FASE_CONTACTO, dias, fecha=FECHA, usuario_id=usuario.id
        )

    fase(8)
    resta = ajustar(
        session, inscripcion.id, T.FASE_CONTACTO, D("-1"), motivo="Error", usuario_id=usuario.id
    )
    fase(1)
    with pytest.raises(ReglaDeNegocioError, match="máximo anual"):
        revertir(session, resta.id, motivo="Error", usuario_id=usuario.id)


def test_el_historial_importado_no_cambia_el_saldo_pero_cuenta_para_la_fase(
    session, inscripcion, usuario, o26
):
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
    session.add(
        CorteImportado(
            integrante_periodo_id=inscripcion.id,
            importacion_id=importacion.id,
            fila_origen=1,
            inicio_origen=D("20"),
            debes_origen=D("16"),
            realizados_origen=D("4"),
            simples=None,
            dias_fase=6,
        )
    )
    session.flush()

    assert pendientes(session, inscripcion.id) == D("16")
    with pytest.raises(ReglaDeNegocioError, match="máximo anual"):
        registrar_actividad(
            session, inscripcion.id, T.FASE_CONTACTO, 3, fecha=FECHA, usuario_id=usuario.id
        )
    registrar_actividad(
        session, inscripcion.id, T.FASE_CONTACTO, 2, fecha=FECHA, usuario_id=usuario.id
    )
    assert pendientes(session, inscripcion.id) == D("14.50")


@pytest.mark.parametrize(
    ("tipo", "cantidad"),
    [
        (T.BRIGADA_SIMPLE, "0.5"),
        (T.AJUSTE_PUNTOS, "0.001"),
        (T.AJUSTE_PUNTOS, "0"),
        (T.AJUSTE_PUNTOS, "NaN"),
    ],
)
def test_rechaza_cantidades_invalidas(session, inscripcion, usuario, tipo, cantidad):
    with pytest.raises(ReglaDeNegocioError):
        ajustar(
            session, inscripcion.id, tipo, D(cantidad), motivo="x", usuario_id=usuario.id
        )


def test_ajuste_exige_motivo(session, inscripcion, usuario):
    with pytest.raises(ReglaDeNegocioError, match="motivo"):
        ajustar(
            session,
            inscripcion.id,
            T.AJUSTE_PUNTOS,
            D("1"),
            motivo="  ",
            usuario_id=usuario.id,
        )


def test_traslado_conserva_el_saldo_sin_sumar_16(session, inscripcion, usuario, o26):
    movimiento = registrar_actividad(
        session, inscripcion.id, T.BRIGADA_DOBLE, 2, fecha=FECHA, usuario_id=usuario.id
    )
    p27 = crear_p27(session, o26)
    nuevas = trasladar_saldos(session, o26.id, p27.id, usuario_id=usuario.id)

    nueva = next(n for n in nuevas if n.integrante_id == inscripcion.integrante_id)
    assert nueva.origen == OrigenSaldo.ARRASTRE
    assert pendientes(session, nueva.id) == D("13.40")
    assert (o26.estado, p27.estado) == ("CERRADO", "ABIERTO")

    # El semestre cerrado ya no cambia; la corrección se hace en el abierto.
    with pytest.raises(ReglaDeNegocioError, match="cerrado"):
        revertir(session, movimiento.id, motivo="Tarde", usuario_id=usuario.id)
    ajustar(
        session, nueva.id, T.AJUSTE_PUNTOS, D("-1.3"), motivo="Error O26", usuario_id=usuario.id
    )
    assert pendientes(session, nueva.id) == D("14.70")
    assert pendientes(session, inscripcion.id) == D("13.40")


def test_traslado_de_saldo_negativo(session, inscripcion, usuario, o26):
    ajustar(
        session, inscripcion.id, T.AJUSTE_PUNTOS, D("20"), motivo="Prueba", usuario_id=usuario.id
    )
    nuevas = trasladar_saldos(
        session, o26.id, crear_p27(session, o26).id, usuario_id=usuario.id
    )
    nueva = next(n for n in nuevas if n.integrante_id == inscripcion.integrante_id)
    assert nueva.puntos_iniciales == D("-4")


def test_quien_regresa_tras_una_pausa_conserva_su_saldo(
    session, persona, inscripcion, usuario, o26
):
    registrar_actividad(
        session, inscripcion.id, T.BRIGADA_SIMPLE, 1, fecha=FECHA, usuario_id=usuario.id
    )
    persona.activo = False
    session.flush()
    p27 = crear_p27(session, o26)
    nuevas = trasladar_saldos(session, o26.id, p27.id, usuario_id=usuario.id)
    assert persona.id not in {n.integrante_id for n in nuevas}

    persona.activo = True
    regreso = inscribir(session, persona.id, p27.id, usuario_id=usuario.id)
    assert (regreso.origen, regreso.puntos_iniciales) == (OrigenSaldo.ARRASTRE, D("15.30"))


def test_no_se_abre_un_semestre_sin_reglas(session, usuario, o26):
    p27 = Periodo(temporada="P", anio=2027)
    session.add(p27)
    session.flush()
    with pytest.raises(ReglaDeNegocioError, match="Faltan reglas en P27"):
        trasladar_saldos(session, o26.id, p27.id, usuario_id=usuario.id)
    assert o26.estado == "ABIERTO"


def test_no_se_abre_un_semestre_sin_meta(session, usuario, o26):
    p27 = crear_p27(session, o26, meta=None)
    with pytest.raises(ReglaDeNegocioError, match="Falta la meta del semestre en P27"):
        trasladar_saldos(session, o26.id, p27.id, usuario_id=usuario.id)
    assert o26.estado == "ABIERTO"


def test_los_semestres_se_ordenan_cronologicamente(session):
    session.add_all([Periodo(temporada="P", anio=2026), Periodo(temporada="O", anio=2025)])
    session.flush()
    codigos = session.scalars(
        select(Periodo.codigo).order_by(Periodo.anio, Periodo.temporada.desc())
    ).all()
    assert codigos == ["O25", "P26", "O26"]


def test_cada_movimiento_queda_en_la_auditoria(session, inscripcion, usuario):
    movimiento = registrar_actividad(
        session, inscripcion.id, T.BRIGADA_SIMPLE, 1, fecha=FECHA, usuario_id=usuario.id
    )
    registro = session.scalars(
        select(Auditoria).where(
            Auditoria.entidad == "movimientos_puntos", Auditoria.entidad_id == movimiento.id
        )
    ).one()
    assert (registro.usuario_id, registro.accion) == (usuario.id, "REGISTRO")
