"""Meta de puntos de cada semestre y actividades que cuentan para ella.

Solo cambia cómo se calcula el avance del semestre. No toca saldos ni movimientos.
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        -- Puntos que se piden en el semestre. Si alguien debe menos, su meta es lo que debe.
        ALTER TABLE periodos
            ADD COLUMN meta_semestre NUMERIC(7,2) CHECK (meta_semestre > 0);

        -- Qué actividades suman al avance del semestre. En otoño, la fase de contacto
        -- no cuenta (pertenece a primavera); los ajustes nunca cuentan.
        ALTER TABLE reglas_puntuacion
            ADD COLUMN cuenta_para_meta BOOLEAN NOT NULL DEFAULT false;

        -- O26: 2 simples, 2 dobles y 5 recaudaciones = 5 puntos.
        UPDATE periodos SET meta_semestre = 5 WHERE codigo = 'O26';
        UPDATE reglas_puntuacion r SET cuenta_para_meta = true
        FROM periodos p, tipos_movimiento t
        WHERE r.periodo_id = p.id AND r.tipo_id = t.id AND p.codigo = 'O26'
          AND t.codigo IN ('BRIGADA_SIMPLE', 'BRIGADA_DOBLE', 'EVENTO_RECAUDACION',
                           'AUSENCIA_SIMPLE', 'AUSENCIA_DOBLE', 'AUSENCIA_EVENTO');
    """)


def downgrade() -> None:
    raise RuntimeError(
        "Revertir esta migración borraría datos. "
        "Restaura un respaldo en una base nueva (docs/respaldos.md)."
    )
