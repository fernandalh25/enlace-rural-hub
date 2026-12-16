"""Datos iniciales: roles, catálogos, O26 y sus reglas. No incluye datos personales."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO roles (codigo, nombre) VALUES
            ('MESA', 'Mesa'),
            ('COORDINADOR', 'Coordinador'),
            ('COORDINADOR_FAP', 'Coordinador FAP'),
            ('COORDINADOR_COMUNIDAD', 'Coordinador de comunidad'),
            ('VOLUNTARIADO', 'Voluntariado');

        INSERT INTO comunidades (nombre) VALUES
            ('Huehuetlilla'), ('Plomosas'), ('Saucillo');

        INSERT INTO microproyectos (codigo) VALUES ('DIA'), ('FAP'), ('PDC'), ('TFE');

        INSERT INTO tipos_movimiento (codigo, nombre, unidad) VALUES
            ('BRIGADA_SIMPLE', 'Brigada simple', 'ASISTENCIA'),
            ('BRIGADA_DOBLE', 'Brigada doble', 'ASISTENCIA'),
            ('EVENTO_RECAUDACION', 'Evento de recaudación', 'ASISTENCIA'),
            ('AUSENCIA_SIMPLE', 'Ausencia a brigada simple', 'AUSENCIA'),
            ('AUSENCIA_DOBLE', 'Ausencia a brigada doble', 'AUSENCIA'),
            ('AUSENCIA_EVENTO', 'Ausencia a evento de recaudación', 'AUSENCIA'),
            ('FASE_CONTACTO', 'Fase de contacto', 'DIA'),
            ('AJUSTE_PUNTOS', 'Ajuste de puntos', 'PUNTO');

        INSERT INTO periodos (temporada, anio, estado) VALUES ('O', 2026, 'ABIERTO');
    """)
    # Los pesos de brigadas y recaudaciones están por confirmar con Mesa
    # (docs/reglas_puntuacion.md). Si cambian, se actualizan en otra migración.
    op.execute("""
        INSERT INTO reglas_puntuacion
            (periodo_id, tipo_id, puntos_por_unidad, cantidad_maxima)
        SELECT p.id, t.id, r.peso, r.maximo
        FROM (VALUES
            ('BRIGADA_SIMPLE', 0.70, NULL::numeric),
            ('BRIGADA_DOBLE', 1.30, NULL),
            ('EVENTO_RECAUDACION', 0.20, NULL),
            ('AUSENCIA_SIMPLE', -0.70, NULL),
            ('AUSENCIA_DOBLE', -1.30, NULL),
            ('AUSENCIA_EVENTO', -0.20, NULL),
            ('FASE_CONTACTO', 0.75, 8),
            ('AJUSTE_PUNTOS', 1.00, NULL)
        ) AS r (codigo, peso, maximo)
        JOIN tipos_movimiento t ON t.codigo = r.codigo
        CROSS JOIN periodos p
        WHERE p.codigo = 'O26';
    """)


def downgrade() -> None:
    raise RuntimeError(
        "Los datos iniciales pueden estar en uso. "
        "Restaura un respaldo en una base nueva (docs/respaldos.md)."
    )
