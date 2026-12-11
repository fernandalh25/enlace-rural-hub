"""Esquema inicial: tablas, restricciones, triggers, vista y permisos."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

PERSONAS = """
CREATE TABLE comunidades (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE microproyectos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo VARCHAR(20) NOT NULL UNIQUE
);

CREATE TABLE integrantes (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre VARCHAR(200) NOT NULL CHECK (btrim(nombre) <> ''),
    nombre_normalizado VARCHAR(200) NOT NULL,
    comunidad_id BIGINT NOT NULL REFERENCES comunidades ON DELETE RESTRICT,
    activo BOOLEAN NOT NULL DEFAULT true,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_integrantes_nombre_normalizado ON integrantes (nombre_normalizado);
CREATE INDEX ix_integrantes_comunidad_id ON integrantes (comunidad_id);

CREATE TABLE usuarios (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_id BIGINT NOT NULL UNIQUE REFERENCES integrantes ON DELETE RESTRICT,
    email VARCHAR(254) NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash VARCHAR(255) NOT NULL,
    activo BOOLEAN NOT NULL DEFAULT true,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE roles (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo VARCHAR(30) NOT NULL UNIQUE,
    nombre VARCHAR(60) NOT NULL
);

-- Un solo rol a la vez: los intervalos de una persona no pueden traslaparse.
CREATE TABLE integrante_roles (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_id BIGINT NOT NULL REFERENCES integrantes ON DELETE RESTRICT,
    rol_id BIGINT NOT NULL REFERENCES roles ON DELETE RESTRICT,
    desde TIMESTAMPTZ NOT NULL,
    hasta TIMESTAMPTZ,
    asignado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    CHECK (hasta > desde),
    CONSTRAINT ex_un_rol_a_la_vez EXCLUDE USING gist (
        integrante_id WITH =,
        tstzrange(desde, hasta, '[)') WITH &&
    )
);

CREATE TABLE integrante_microproyectos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_id BIGINT NOT NULL REFERENCES integrantes ON DELETE RESTRICT,
    microproyecto_id BIGINT NOT NULL REFERENCES microproyectos ON DELETE RESTRICT,
    desde DATE NOT NULL,
    hasta DATE,
    CHECK (hasta > desde),
    CONSTRAINT ex_un_microproyecto_a_la_vez EXCLUDE USING gist (
        integrante_id WITH =,
        daterange(desde, hasta, '[)') WITH &&
    )
);
"""

PUNTOS = """
CREATE TABLE periodos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    temporada VARCHAR(1) NOT NULL CHECK (temporada IN ('P', 'O')),
    anio SMALLINT NOT NULL CHECK (anio BETWEEN 2000 AND 2099),
    codigo VARCHAR(3) NOT NULL UNIQUE
        GENERATED ALWAYS AS (temporada || lpad((anio % 100)::text, 2, '0')) STORED,
    fecha_inicio DATE,
    fecha_fin DATE,
    puntos_nuevo_ingreso NUMERIC(7,2) NOT NULL DEFAULT 16,
    estado VARCHAR(10) NOT NULL DEFAULT 'PLANEADO'
        CHECK (estado IN ('PLANEADO', 'ABIERTO', 'CERRADO')),
    UNIQUE (anio, temporada),
    CHECK (fecha_fin > fecha_inicio)
);
CREATE UNIQUE INDEX uq_periodos_un_abierto ON periodos (estado) WHERE estado = 'ABIERTO';

CREATE TABLE tipos_movimiento (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo VARCHAR(30) NOT NULL UNIQUE,
    nombre VARCHAR(80) NOT NULL,
    unidad VARCHAR(10) NOT NULL
        CHECK (unidad IN ('ASISTENCIA', 'AUSENCIA', 'DIA', 'PUNTO'))
);

CREATE TABLE reglas_puntuacion (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL REFERENCES periodos ON DELETE RESTRICT,
    tipo_id BIGINT NOT NULL REFERENCES tipos_movimiento ON DELETE RESTRICT,
    puntos_por_unidad NUMERIC(7,2) NOT NULL CHECK (puntos_por_unidad <> 'NaN'),
    cantidad_maxima NUMERIC(7,2) CHECK (cantidad_maxima > 0 AND cantidad_maxima <> 'NaN'),
    UNIQUE (periodo_id, tipo_id)
);
COMMENT ON COLUMN reglas_puntuacion.cantidad_maxima IS
    'Máximo por persona en el año calendario; NULL = sin máximo';

CREATE TABLE integrante_periodos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_id BIGINT NOT NULL REFERENCES integrantes ON DELETE RESTRICT,
    periodo_id BIGINT NOT NULL REFERENCES periodos ON DELETE RESTRICT,
    puntos_iniciales NUMERIC(7,2) NOT NULL CHECK (puntos_iniciales <> 'NaN'),
    origen VARCHAR(12) NOT NULL CHECK (origen IN ('NUEVO', 'ARRASTRE', 'IMPORTACION')),
    fecha_ingreso DATE,
    UNIQUE (integrante_id, periodo_id)
);
CREATE INDEX ix_integrante_periodos_periodo_id ON integrante_periodos (periodo_id);

CREATE TABLE movimientos_puntos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_periodo_id BIGINT NOT NULL REFERENCES integrante_periodos ON DELETE RESTRICT,
    tipo_id BIGINT NOT NULL REFERENCES tipos_movimiento ON DELETE RESTRICT,
    clase VARCHAR(10) NOT NULL CHECK (clase IN ('REGISTRO', 'AJUSTE', 'REVERSO')),
    cantidad NUMERIC(7,2) NOT NULL CHECK (cantidad <> 0 AND cantidad <> 'NaN'),
    peso_aplicado NUMERIC(7,2) NOT NULL CHECK (peso_aplicado <> 'NaN'),
    puntos NUMERIC(7,2) NOT NULL GENERATED ALWAYS AS (cantidad * peso_aplicado) STORED,
    fecha_actividad DATE,
    motivo VARCHAR(500),
    revierte_id BIGINT UNIQUE REFERENCES movimientos_puntos ON DELETE RESTRICT,
    creado_por BIGINT NOT NULL REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_registro CHECK (
        clase <> 'REGISTRO' OR (cantidad > 0 AND fecha_actividad IS NOT NULL)
    ),
    CONSTRAINT ck_motivo CHECK (
        clase = 'REGISTRO' OR btrim(COALESCE(motivo, '')) <> ''
    ),
    CONSTRAINT ck_reverso CHECK ((clase = 'REVERSO') = (revierte_id IS NOT NULL))
);
CREATE INDEX ix_movimientos_puntos_integrante_periodo_id
    ON movimientos_puntos (integrante_periodo_id);
"""

CONTROL = """
CREATE TABLE importaciones (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL REFERENCES periodos ON DELETE RESTRICT,
    commit_sha VARCHAR(64) NOT NULL,
    checksum_sha256 VARCHAR(64) NOT NULL CHECK (checksum_sha256 ~ '^[0-9a-f]{64}$'),
    estado VARCHAR(10) NOT NULL CHECK (estado IN ('COMPLETADA', 'FALLIDA')),
    filas_leidas INTEGER NOT NULL CHECK (filas_leidas >= 0),
    reporte JSONB NOT NULL,
    ejecutada_en TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_importaciones_completada
    ON importaciones (periodo_id) WHERE estado = 'COMPLETADA';

CREATE TABLE cortes_importados (
    integrante_periodo_id BIGINT PRIMARY KEY
        REFERENCES integrante_periodos ON DELETE RESTRICT,
    importacion_id BIGINT NOT NULL REFERENCES importaciones ON DELETE RESTRICT,
    fila_origen INTEGER NOT NULL CHECK (fila_origen > 0),
    inicio_origen NUMERIC(7,2) NOT NULL,
    debes_origen NUMERIC(7,2) NOT NULL,
    realizados_origen NUMERIC(7,2) NOT NULL,
    simples INTEGER CHECK (simples >= 0),
    dobles INTEGER CHECK (dobles >= 0),
    recaudaciones INTEGER CHECK (recaudaciones >= 0),
    ausencias_eventos INTEGER CHECK (ausencias_eventos >= 0),
    ausencias_simples INTEGER CHECK (ausencias_simples >= 0),
    ausencias_dobles INTEGER CHECK (ausencias_dobles >= 0),
    dias_fase INTEGER CHECK (dias_fase >= 0),
    UNIQUE (importacion_id, fila_origen)
);

CREATE TABLE auditoria (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    accion VARCHAR(50) NOT NULL,
    entidad VARCHAR(50) NOT NULL,
    entidad_id BIGINT NOT NULL,
    antes JSONB,
    despues JSONB,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_auditoria_entidad ON auditoria (entidad, entidad_id);
"""

# Reglas que dependen de otras filas y no pueden expresarse con un CHECK.
TRIGGER = """
CREATE FUNCTION validar_movimiento_puntos() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    codigo_tipo text;
    estado_periodo text;
    original movimientos_puntos%ROWTYPE;
BEGIN
    -- FOR SHARE impide que el periodo se cierre mientras se guarda el movimiento.
    SELECT p.estado INTO estado_periodo
    FROM periodos p
    JOIN integrante_periodos ip ON ip.periodo_id = p.id
    WHERE ip.id = NEW.integrante_periodo_id
    FOR SHARE OF p;
    IF estado_periodo IS DISTINCT FROM 'ABIERTO' THEN
        RAISE EXCEPTION 'El periodo no está abierto' USING ERRCODE = 'check_violation';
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

CREATE TRIGGER tr_validar_movimiento_puntos
BEFORE INSERT OR UPDATE ON movimientos_puntos
FOR EACH ROW EXECUTE FUNCTION validar_movimiento_puntos();
"""

VISTA = """
CREATE VIEW saldos_puntos AS
SELECT
    ip.id AS integrante_periodo_id,
    ip.integrante_id,
    ip.periodo_id,
    ip.puntos_iniciales,
    COALESCE(SUM(m.puntos), 0) AS puntos_acumulados,
    ip.puntos_iniciales - COALESCE(SUM(m.puntos), 0) AS puntos_pendientes
FROM integrante_periodos ip
LEFT JOIN movimientos_puntos m ON m.integrante_periodo_id = ip.id
GROUP BY ip.id;
"""

# `enlace_app` se crea al inicializar la base (configs en docker-compose.yml).
# No tiene DELETE en ninguna tabla.
PERMISOS = """
GRANT USAGE ON SCHEMA public TO enlace_app;

-- Catálogos y vista: solo lectura.
GRANT SELECT ON comunidades, microproyectos, roles, tipos_movimiento, saldos_puntos
    TO enlace_app;

-- Historial: se consulta y se agrega, pero no se modifica.
GRANT SELECT, INSERT ON
    integrante_periodos, movimientos_puntos, reglas_puntuacion,
    importaciones, cortes_importados, auditoria
    TO enlace_app;

GRANT SELECT, INSERT, UPDATE ON integrantes, usuarios TO enlace_app;

-- En estas tablas solo se actualizan las columnas indicadas.
GRANT SELECT, INSERT, UPDATE (hasta)
    ON integrante_roles, integrante_microproyectos TO enlace_app;
GRANT SELECT, INSERT, UPDATE (estado, fecha_inicio, fecha_fin)
    ON periodos TO enlace_app;
"""


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    for bloque in (PERSONAS, PUNTOS, CONTROL, TRIGGER, VISTA, PERMISOS):
        op.execute(bloque)


def downgrade() -> None:
    raise RuntimeError(
        "Revertir el esquema inicial borraría todos los datos. "
        "Restaura un respaldo en una base nueva (docs/respaldos.md)."
    )
