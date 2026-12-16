"""Presupuesto, etapa 7: versiones de parcialidades, revisiones con línea base, precio
confirmado y excepción de cupo en las salidas, un solo pago de transporte por salida y
supuestos de proyección (solo en la demo).

Solo agrega columnas, tablas y reglas. Los datos existentes no cambian.
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TRAZA = """
    version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    creado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT now()
"""

PARCIALIDADES = """
-- Una parcialidad que cambia no se edita: se marca como reemplazada y se crea otra, igual
-- que las tarifas. Así se puede cambiar el número de parcialidades sin borrar filas y las
-- obligaciones ya generadas siguen apuntando a la versión con la que se crearon.
ALTER TABLE vencimientos_cuota ADD COLUMN reemplazado_en TIMESTAMPTZ;
ALTER TABLE vencimientos_cuota DROP CONSTRAINT vencimientos_cuota_periodo_id_numero_key;
ALTER TABLE vencimientos_cuota DROP CONSTRAINT vencimientos_cuota_periodo_id_fecha_limite_key;
CREATE UNIQUE INDEX uq_vencimientos_vigente_numero
    ON vencimientos_cuota (periodo_id, numero) WHERE reemplazado_en IS NULL;
CREATE UNIQUE INDEX uq_vencimientos_vigente_fecha
    ON vencimientos_cuota (periodo_id, fecha_limite) WHERE reemplazado_en IS NULL;
"""

REVISIONES = """
-- Cada aprobación, revisión extraordinaria y cierre guarda la proyección de ese momento
-- (línea base). La vigente es la de número mayor; las anteriores se conservan.
CREATE TABLE revisiones_presupuesto (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    numero SMALLINT NOT NULL CHECK (numero > 0),
    tipo VARCHAR(10) NOT NULL CHECK (tipo IN ('APROBACION', 'REVISION', 'CIERRE')),
    motivo VARCHAR(500),
    linea_base JSONB NOT NULL,
    cambios JSONB,
    creado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (periodo_id, numero),
    CHECK (tipo = 'APROBACION' OR btrim(motivo) <> '')
);
"""

SALIDAS = """
-- Precio acordado con el proveedor: una salida con precio confirmado ya no sigue los
-- cambios de tarifa. Excepción de cupo: Mesa autoriza realizar una salida con menos
-- participantes que el mínimo, con motivo.
ALTER TABLE salidas_brigada
    ADD COLUMN precio_confirmado_en TIMESTAMPTZ,
    ADD COLUMN precio_confirmado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    ADD COLUMN excepcion_cupo_motivo VARCHAR(500),
    ADD COLUMN excepcion_cupo_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    ADD CONSTRAINT ck_salidas_precio
        CHECK ((precio_confirmado_en IS NULL) = (precio_confirmado_por IS NULL)),
    ADD CONSTRAINT ck_salidas_excepcion
        CHECK ((excepcion_cupo_motivo IS NULL) = (excepcion_cupo_por IS NULL)),
    ADD CONSTRAINT ck_salidas_excepcion_realizada
        CHECK (excepcion_cupo_motivo IS NULL OR estado = 'REALIZADA');

-- Una salida tiene a lo más un pago de transporte vigente.
CREATE FUNCTION verificar_pago_unico_salida() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NEW.salida_brigada_id IS NULL THEN
        RETURN NULL;
    END IF;
    PERFORM 1 FROM salidas_brigada WHERE id = NEW.salida_brigada_id FOR UPDATE;
    IF (
        SELECT count(*) FROM asignaciones_gasto a JOIN gastos g ON g.id = a.gasto_id
        WHERE a.salida_brigada_id = NEW.salida_brigada_id
          AND g.categoria = 'TRANSPORTE' AND g.anulado_en IS NULL
    ) > 1 THEN
        RAISE EXCEPTION 'La salida % ya tiene un pago de transporte', NEW.salida_brigada_id
            USING ERRCODE = 'unique_violation';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER tg_asignaciones_pago_unico_salida AFTER INSERT ON asignaciones_gasto
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verificar_pago_unico_salida();
CREATE INDEX ix_asignaciones_gasto_salida_brigada_id ON asignaciones_gasto (salida_brigada_id);
"""

SUPUESTOS = f"""
-- Supuestos de la proyección, como «Recursos complementarios estimados». Siempre son
-- simulados: el trigger de entorno impide que existan fuera de la base de demo. No son
-- dinero: no crean movimientos, ingresos ni pagos. Se quitan con activo = false.
CREATE TABLE supuestos_proyeccion (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    codigo VARCHAR(40) NOT NULL CHECK (codigo ~ '^[A-Z0-9_]+$'),
    nombre VARCHAR(120) NOT NULL CHECK (btrim(nombre) <> ''),
    descripcion VARCHAR(500),
    monto NUMERIC(14,2) NOT NULL CHECK (monto >= 0),
    activo BOOLEAN NOT NULL DEFAULT true,
    simulado BOOLEAN NOT NULL DEFAULT true CHECK (simulado),
    {TRAZA},
    UNIQUE (periodo_id, codigo)
);
CREATE TRIGGER tg_supuestos_proyeccion_simulado
    BEFORE INSERT OR UPDATE OF simulado ON supuestos_proyeccion
    FOR EACH ROW EXECUTE FUNCTION exigir_entorno_demo();
"""

PERMISOS = """
GRANT SELECT, INSERT ON revisiones_presupuesto TO enlace_app;
GRANT SELECT, INSERT,
      UPDATE (nombre, descripcion, monto, activo, version, actualizado_por, actualizado_en)
    ON supuestos_proyeccion TO enlace_app;
"""


def upgrade() -> None:
    for bloque in (PARCIALIDADES, REVISIONES, SALIDAS, SUPUESTOS, PERMISOS):
        op.execute(bloque)


def downgrade() -> None:
    raise RuntimeError(
        "Revertir esta migración borraría datos. "
        "Restaura un respaldo en una base nueva (docs/respaldos.md)."
    )
