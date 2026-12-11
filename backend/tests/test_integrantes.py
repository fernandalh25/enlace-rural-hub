from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from app.models import (
    IntegranteMicroproyecto,
    IntegranteRol,
    Microproyecto,
    Rol,
    saldos_puntos,
)
from app.models.enums import CodigoRol, CodigoTipo
from app.services.errores import ReglaDeNegocioError
from app.services.integrantes import cambiar_microproyecto, cambiar_rol, normalizar_nombre
from app.services.puntuacion import registrar_actividad, revertir

FECHA = date(2026, 9, 12)


def test_cambiar_de_rol_conserva_identidad_y_puntos(session, persona, inscripcion, usuario):
    id_original, comunidad_original = persona.id, persona.comunidad_id
    movimientos = []
    secuencia = [
        CodigoRol.COORDINADOR,
        CodigoRol.COORDINADOR_FAP,
        CodigoRol.COORDINADOR_COMUNIDAD,
        CodigoRol.MESA,
        CodigoRol.VOLUNTARIADO,
    ]
    # Se registran puntos con cada rol, incluido Mesa.
    for rol in secuencia:
        cambiar_rol(session, persona.id, rol, usuario_id=usuario.id)
        movimientos.append(
            registrar_actividad(
                session,
                inscripcion.id,
                CodigoTipo.BRIGADA_SIMPLE,
                1,
                fecha=FECHA,
                usuario_id=usuario.id,
            )
        )
    # También se puede corregir lo registrado mientras tenía otro rol.
    revertir(session, movimientos[0].id, motivo="Corrección", usuario_id=usuario.id)

    session.refresh(persona)
    assert (persona.id, persona.comunidad_id) == (id_original, comunidad_original)
    saldo = session.scalars(
        select(saldos_puntos.c.puntos_pendientes).where(
            saldos_puntos.c.integrante_id == persona.id
        )
    ).one()
    assert saldo == D("13.20")  # 16 - 4 * 0.7

    historial = session.execute(
        select(Rol.codigo, IntegranteRol.hasta)
        .join(Rol, Rol.id == IntegranteRol.rol_id)
        .where(IntegranteRol.integrante_id == persona.id)
        .order_by(IntegranteRol.desde)
    ).all()
    assert [h.codigo for h in historial] == ["VOLUNTARIADO", *secuencia]
    assert [h.hasta is None for h in historial] == [False] * 5 + [True]


def test_no_se_asigna_el_mismo_rol_dos_veces(session, persona, usuario):
    with pytest.raises(ReglaDeNegocioError, match="ya tiene ese rol"):
        cambiar_rol(session, persona.id, CodigoRol.VOLUNTARIADO, usuario_id=usuario.id)


def test_cambiar_de_microproyecto_guarda_el_historial(session, persona, usuario):
    cambiar_microproyecto(
        session, persona.id, "FAP", desde=date(2026, 10, 1), usuario_id=usuario.id
    )
    historial = session.execute(
        select(
            Microproyecto.codigo,
            IntegranteMicroproyecto.desde,
            IntegranteMicroproyecto.hasta,
        )
        .join(Microproyecto, Microproyecto.id == IntegranteMicroproyecto.microproyecto_id)
        .where(IntegranteMicroproyecto.integrante_id == persona.id)
        .order_by(IntegranteMicroproyecto.desde)
    ).all()
    assert [tuple(h) for h in historial] == [
        ("DIA", date(2026, 8, 10), date(2026, 10, 1)),
        ("FAP", date(2026, 10, 1), None),
    ]


def test_normalizar_nombre():
    assert normalizar_nombre("  Pérsona   FICTICIA ") == "persona ficticia"
