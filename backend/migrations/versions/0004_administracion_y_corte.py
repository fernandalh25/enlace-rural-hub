"""Cuentas de administración sin persona y fecha de corte de cada periodo."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        -- Una cuenta de administración no está ligada a nadie del voluntariado:
        -- no lleva puntos, comunidad ni microproyecto, y tiene los permisos de Mesa.
        ALTER TABLE usuarios ALTER COLUMN integrante_id DROP NOT NULL;
        ALTER TABLE usuarios
            ADD COLUMN es_administracion BOOLEAN NOT NULL DEFAULT false,
            ADD CONSTRAINT ck_usuarios_administracion
                CHECK ((integrante_id IS NULL) = es_administracion);

        -- Las actividades hasta esta fecha ya vienen en la carga del periodo.
        ALTER TABLE periodos ADD COLUMN fecha_corte DATE;
        GRANT UPDATE (fecha_corte) ON periodos TO enlace_app;

        CREATE OR REPLACE FUNCTION validar_movimiento_puntos() RETURNS trigger
        LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
        DECLARE
            codigo_tipo text;
            estado_periodo text;
            corte date;
            original movimientos_puntos%ROWTYPE;
        BEGIN
            -- FOR SHARE impide que el periodo se cierre mientras se guarda el movimiento.
            SELECT p.estado, p.fecha_corte INTO estado_periodo, corte
            FROM periodos p
            JOIN integrante_periodos ip ON ip.periodo_id = p.id
            WHERE ip.id = NEW.integrante_periodo_id
            FOR SHARE OF p;
            IF estado_periodo IS DISTINCT FROM 'ABIERTO' THEN
                RAISE EXCEPTION 'El periodo no está abierto' USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.clase = 'REGISTRO' AND NEW.fecha_actividad <= corte THEN
                RAISE EXCEPTION 'La actividad es anterior o igual a la fecha de corte'
                    USING ERRCODE = 'check_violation';
            END IF;

            SELECT codigo INTO codigo_tipo FROM tipos_movimiento WHERE id = NEW.tipo_id;
            IF codigo_tipo = 'AJUSTE_PUNTOS' THEN
                IF NEW.clase = 'REGISTRO' THEN
                    RAISE EXCEPTION 'AJUSTE_PUNTOS solo se usa en correcciones'
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF NEW.cantidad <> trunc(NEW.cantidad) THEN
                RAISE EXCEPTION 'La cantidad debe ser un número entero'
                    USING ERRCODE = 'check_violation';
            END IF;

            IF NEW.clase = 'REVERSO' THEN
                SELECT * INTO original FROM movimientos_puntos WHERE id = NEW.revierte_id;
                IF NOT FOUND
                   OR original.clase = 'REVERSO'
                   OR NEW.integrante_periodo_id <> original.integrante_periodo_id
                   OR NEW.tipo_id <> original.tipo_id
                   OR NEW.peso_aplicado <> original.peso_aplicado
                   OR NEW.cantidad <> -original.cantidad THEN
                    RAISE EXCEPTION 'El reverso no corresponde al movimiento original'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;
            RETURN NEW;
        END $$;
    """)


def downgrade() -> None:
    raise RuntimeError(
        "Revertir esta migración borraría datos. "
        "Restaura un respaldo en una base nueva (docs/respaldos.md)."
    )
