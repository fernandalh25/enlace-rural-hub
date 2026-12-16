"""Cuentas de prueba de la demo con datos reales. Datos ficticios."""

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.auth.seguridad import verificar_password
from app.cuentas_demo import CONTRASENA_DEMO, crear_cuentas
from app.models import Integrante, Obligacion, Usuario
from app.models.enums import CodigoRol
from app.services.errores import ReglaDeNegocioError


def _marcar_demo(session: Session) -> None:
    session.execute(text("SELECT set_config('enlace.entorno', 'demo', true)"))


def test_se_niega_fuera_de_la_demo(session: Session, persona: Integrante):
    with pytest.raises(ReglaDeNegocioError, match="demo"):
        crear_cuentas(session, {CodigoRol.VOLUNTARIADO: persona.id})
    assert session.scalar(select(func.count()).select_from(Usuario)) == 0


def test_liga_personas_existentes(session: Session, persona: Integrante):
    _marcar_demo(session)
    integrantes = session.scalar(select(func.count()).select_from(Integrante))
    assert crear_cuentas(session, {CodigoRol.VOLUNTARIADO: persona.id}) == [
        ("voluntariado@demo.invalid", "creada")
    ]
    usuario = session.scalars(select(Usuario).where(Usuario.integrante_id == persona.id)).one()
    assert verificar_password(usuario.password_hash, CONTRASENA_DEMO)
    assert not usuario.debe_cambiar_password
    # Repetir no duplica, y no se crean personas ni obligaciones.
    assert crear_cuentas(session, {CodigoRol.VOLUNTARIADO: persona.id}) == [
        ("voluntariado@demo.invalid", "ya existía")
    ]
    assert session.scalar(select(func.count()).select_from(Integrante)) == integrantes
    assert session.scalar(select(func.count()).select_from(Obligacion)) == 0


def test_exige_el_rol_vigente(session: Session, persona: Integrante):
    _marcar_demo(session)
    with pytest.raises(ReglaDeNegocioError, match="rol"):
        crear_cuentas(session, {CodigoRol.MESA: persona.id})


# ------------------------------------------------------------ Preparar la demo


def test_preparar_demo_reabre_el_periodo_y_crea_el_supuesto(session: Session, persona, o26):
    from decimal import Decimal

    from app.models import Auditoria, MovimientoCaja, PresupuestoSemestral, SupuestoProyeccion
    from app.preparar_demo import preparar

    session.add(
        PresupuestoSemestral(
            periodo_id=o26.id, cuota_total=Decimal("2401"), num_parcialidades=4,
            cupo_minimo=6, capacidad_habitual=13,
        )
    )  # fmt: skip
    o26.estado = "CERRADO"
    session.flush()
    with pytest.raises(ReglaDeNegocioError, match="demo"):
        preparar(session, "O26", {}, Decimal("150000"))
    assert o26.estado == "CERRADO"

    _marcar_demo(session)
    resultado = preparar(session, "O26", {CodigoRol.VOLUNTARIADO: persona.id}, Decimal("150000"))
    assert resultado["periodo"] == "cerrado → abierto"
    assert resultado["supuesto"] == "creado (150000)"
    assert resultado["cuentas"] == [("voluntariado@demo.invalid", "creada")]
    session.refresh(o26)
    assert o26.estado == "ABIERTO"
    supuesto = session.scalars(select(SupuestoProyeccion)).one()
    assert (supuesto.codigo, supuesto.monto, supuesto.simulado) == (
        "RECURSOS_COMPLEMENTARIOS", Decimal("150000"), True,
    )  # fmt: skip
    assert session.scalar(select(func.count()).select_from(MovimientoCaja)) == 0
    assert session.scalar(
        select(func.count()).select_from(Auditoria).where(Auditoria.accion == "REABRIR_PERIODO_DEMO")
    ) == 1

    # Repetirlo no duplica nada.
    otra_vez = preparar(session, "O26", {}, Decimal("1"))
    assert otra_vez["periodo"] == "ya estaba abierto"
    assert otra_vez["supuesto"].startswith("ya existía")
    assert session.scalar(select(func.count()).select_from(SupuestoProyeccion)) == 1
