"""Lotes de movimientos y cambio obligatorio de la contraseña temporal."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        -- El frontend genera el id del lote. Si el mismo lote se envía dos veces,
        -- se reconoce y no se guarda de nuevo.
        CREATE TABLE lotes_movimientos (
            id UUID PRIMARY KEY,
            descripcion VARCHAR(200) NOT NULL CHECK (btrim(descripcion) <> ''),
            fecha_actividad DATE,
            creado_por BIGINT NOT NULL REFERENCES usuarios ON DELETE RESTRICT,
            creado_en TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        ALTER TABLE movimientos_puntos
            ADD COLUMN lote_id UUID REFERENCES lotes_movimientos ON DELETE RESTRICT;
        CREATE INDEX ix_movimientos_puntos_lote_id ON movimientos_puntos (lote_id);

        ALTER TABLE usuarios
            ADD COLUMN debe_cambiar_password BOOLEAN NOT NULL DEFAULT true;

        GRANT SELECT, INSERT ON lotes_movimientos TO enlace_app;
    """)


def downgrade() -> None:
    raise RuntimeError(
        "Revertir esta migración borraría datos. "
        "Restaura un respaldo en una base nueva (docs/respaldos.md)."
    )
