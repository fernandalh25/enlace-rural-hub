"""Presupuesto, etapa 1: catálogo de fondos y configuración del semestre.

Solo agrega tablas y una columna en importaciones. No modifica datos de voluntariado.
Ver docs/presupuesto/esquema.md. Aquí no hay movimientos de dinero (migración 0007).
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

# Columnas de trazabilidad de las tablas que se editan. NULL en *_por = proceso del
# sistema (por ejemplo, el ETL). `version` se usa para detectar ediciones simultáneas.
TRAZA = """
    version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    creado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT now()
"""

CATALOGO = """
-- Qué microproyectos existen en cada comunidad. Se desactiva, nunca se borra.
CREATE TABLE comunidad_microproyectos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    comunidad_id BIGINT NOT NULL REFERENCES comunidades ON DELETE RESTRICT,
    microproyecto_id BIGINT NOT NULL REFERENCES microproyectos ON DELETE RESTRICT,
    activo BOOLEAN NOT NULL DEFAULT true,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (comunidad_id, microproyecto_id)
);

INSERT INTO comunidad_microproyectos (comunidad_id, microproyecto_id)
SELECT c.id, m.id
FROM (VALUES
    ('Saucillo', 'PDC'), ('Saucillo', 'DIA'), ('Saucillo', 'TFE'),
    ('Plomosas', 'PDC'), ('Plomosas', 'DIA'), ('Plomosas', 'TFE'), ('Plomosas', 'FAP'),
    ('Huehuetlilla', 'PDC'), ('Huehuetlilla', 'FAP'), ('Huehuetlilla', 'TFE')
) AS v (comunidad, microproyecto)
JOIN comunidades c ON c.nombre = v.comunidad
JOIN microproyectos m ON m.codigo = v.microproyecto;

-- Identidad permanente de cada fondo: el general de una comunidad o el de un
-- microproyecto dentro de ella. Los montos van por semestre en fondos_periodo.
CREATE TABLE fondos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    comunidad_id BIGINT NOT NULL REFERENCES comunidades ON DELETE RESTRICT,
    microproyecto_id BIGINT REFERENCES microproyectos ON DELETE RESTRICT,
    tipo VARCHAR(13) NOT NULL CHECK (tipo IN ('GENERAL', 'MICROPROYECTO')),
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_fondos_tipo CHECK ((tipo = 'GENERAL') = (microproyecto_id IS NULL)),
    -- Un fondo de microproyecto solo existe si la combinación existe.
    CONSTRAINT fk_fondos_combinacion FOREIGN KEY (comunidad_id, microproyecto_id)
        REFERENCES comunidad_microproyectos (comunidad_id, microproyecto_id)
        ON DELETE RESTRICT
);
CREATE UNIQUE INDEX uq_fondos_microproyecto ON fondos (comunidad_id, microproyecto_id);
CREATE UNIQUE INDEX uq_fondos_general ON fondos (comunidad_id)
    WHERE microproyecto_id IS NULL;

-- Quién administra cada fondo. Es independiente del rol de la sesión: una persona
-- puede tener varios fondos y un fondo, varias personas. Se retira con `hasta`.
CREATE TABLE fondo_responsables (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fondo_id BIGINT NOT NULL REFERENCES fondos ON DELETE RESTRICT,
    integrante_id BIGINT NOT NULL REFERENCES integrantes ON DELETE RESTRICT,
    desde TIMESTAMPTZ NOT NULL DEFAULT now(),
    hasta TIMESTAMPTZ,
    asignado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    retirado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    motivo_retiro VARCHAR(500),
    CHECK (hasta > desde),
    CONSTRAINT ck_fondo_responsables_retiro CHECK (hasta IS NOT NULL OR retirado_por IS NULL),
    CONSTRAINT ex_responsable_una_vez EXCLUDE USING gist (
        fondo_id WITH =, integrante_id WITH =, tstzrange(desde, hasta) WITH &&
    )
);
CREATE INDEX ix_fondo_responsables_integrante_id ON fondo_responsables (integrante_id);
"""

CONFIGURACION = f"""
-- Parámetros financieros de un semestre. Las fechas siguen en `periodos`.
CREATE TABLE presupuestos_semestrales (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL UNIQUE REFERENCES periodos ON DELETE RESTRICT,
    moneda CHAR(3) NOT NULL DEFAULT 'MXN' CHECK (moneda = 'MXN'),
    cuota_total NUMERIC(14,2) NOT NULL CHECK (cuota_total >= 0),
    num_parcialidades SMALLINT NOT NULL CHECK (num_parcialidades BETWEEN 1 AND 12),
    cupo_minimo SMALLINT NOT NULL CHECK (cupo_minimo > 0),
    capacidad_habitual SMALLINT NOT NULL CHECK (capacidad_habitual > 0),
    fase_habilitada BOOLEAN NOT NULL DEFAULT false,
    estado VARCHAR(9) NOT NULL DEFAULT 'BORRADOR'
        CHECK (estado IN ('BORRADOR', 'APROBADO', 'CERRADO')),
    importacion_id BIGINT REFERENCES importaciones ON DELETE RESTRICT,
    {TRAZA}
);

-- Saldo de caja con el que empieza el semestre. Solo existe cuando alguien de Mesa
-- lo confirma: si no hay fila, el saldo es desconocido (nunca cero).
CREATE TABLE aperturas_caja (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL UNIQUE
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    saldo_general_inicial NUMERIC(14,2) NOT NULL CHECK (saldo_general_inicial <> 'NaN'),
    saldo_central NUMERIC(14,2) CHECK (saldo_central <> 'NaN'),
    saldo_custodia NUMERIC(14,2) CHECK (saldo_custodia >= 0),
    referencia VARCHAR(200) NOT NULL CHECK (btrim(referencia) <> ''),
    confirmado_por BIGINT NOT NULL REFERENCES usuarios ON DELETE RESTRICT,
    confirmado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- El desglose va completo o no va.
    CONSTRAINT ck_aperturas_desglose CHECK (
        (saldo_central IS NULL) = (saldo_custodia IS NULL)
        AND (saldo_central IS NULL OR saldo_central + saldo_custodia = saldo_general_inicial)
    )
);

CREATE TABLE vencimientos_cuota (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    numero SMALLINT NOT NULL CHECK (numero > 0),
    fecha_limite DATE NOT NULL,
    monto NUMERIC(14,2) NOT NULL CHECK (monto > 0),
    {TRAZA},
    UNIQUE (periodo_id, numero),
    UNIQUE (periodo_id, fecha_limite)
);

-- Una tarifa usada por una salida no se edita: se reemplaza por otra versión.
CREATE TABLE tarifas_transporte (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    comunidad_id BIGINT NOT NULL REFERENCES comunidades ON DELETE RESTRICT,
    tipo_brigada VARCHAR(6) NOT NULL CHECK (tipo_brigada IN ('SIMPLE', 'DOBLE')),
    plazas SMALLINT NOT NULL CHECK (plazas > 0),
    monto NUMERIC(14,2) NOT NULL CHECK (monto >= 0),
    incluye_iva BOOLEAN NOT NULL,
    reemplazada_en TIMESTAMPTZ,
    {TRAZA},
    UNIQUE (periodo_id, comunidad_id, tipo_brigada, plazas, version)
);
CREATE UNIQUE INDEX uq_tarifas_transporte_vigente
    ON tarifas_transporte (periodo_id, comunidad_id, tipo_brigada, plazas)
    WHERE reemplazada_en IS NULL;

-- Cuántas salidas se planean; no son salidas con fecha (esas van en la 0007).
CREATE TABLE plan_transporte (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    comunidad_id BIGINT NOT NULL REFERENCES comunidades ON DELETE RESTRICT,
    tipo_brigada VARCHAR(6) NOT NULL CHECK (tipo_brigada IN ('SIMPLE', 'DOBLE')),
    plazas SMALLINT NOT NULL CHECK (plazas > 0),
    cantidad SMALLINT NOT NULL CHECK (cantidad >= 0),
    {TRAZA},
    UNIQUE (periodo_id, comunidad_id, tipo_brigada, plazas)
);

CREATE TABLE rifas (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    codigo VARCHAR(10) NOT NULL CHECK (codigo ~ '^[A-Z0-9_-]+$'),
    nombre VARCHAR(120) NOT NULL CHECK (btrim(nombre) <> ''),
    boletos_por_integrante SMALLINT NOT NULL CHECK (boletos_por_integrante > 0),
    precio_boleto NUMERIC(14,2) NOT NULL CHECK (precio_boleto > 0),
    fecha_anuncio DATE,
    fecha_limite DATE,
    fecha_sorteo DATE,
    estado VARCHAR(10) NOT NULL DEFAULT 'BORRADOR'
        CHECK (estado IN ('BORRADOR', 'PUBLICADA', 'CERRADA', 'CANCELADA')),
    {TRAZA},
    UNIQUE (periodo_id, codigo),
    CHECK (fecha_limite >= fecha_anuncio),
    CHECK (fecha_sorteo >= fecha_limite)
);

CREATE TABLE fondos_periodo (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fondo_id BIGINT NOT NULL REFERENCES fondos ON DELETE RESTRICT,
    periodo_id BIGINT NOT NULL
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    asignacion_nueva NUMERIC(14,2) NOT NULL CHECK (asignacion_nueva >= 0),
    -- Sobrante del semestre anterior. NULL = todavía no se concilia.
    arrastre_confirmado NUMERIC(14,2) CHECK (arrastre_confirmado <> 'NaN'),
    arrastre_confirmado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    estado VARCHAR(7) NOT NULL DEFAULT 'ACTIVO' CHECK (estado IN ('ACTIVO', 'CERRADO')),
    {TRAZA},
    UNIQUE (fondo_id, periodo_id)
);
CREATE INDEX ix_fondos_periodo_periodo_id ON fondos_periodo (periodo_id);

CREATE TABLE gastos_operativos_config (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    codigo VARCHAR(20) NOT NULL CHECK (codigo ~ '^[A-Z0-9_]+$'),
    concepto VARCHAR(120) NOT NULL CHECK (btrim(concepto) <> ''),
    periodicidad VARCHAR(7) NOT NULL CHECK (periodicidad IN ('MENSUAL', 'ANUAL', 'UNICA')),
    costo_unitario NUMERIC(14,2) NOT NULL CHECK (costo_unitario >= 0),
    -- Veces que se cuenta en el semestre: 6 meses, o 0.5 de un pago anual.
    cantidad_semestre NUMERIC(6,2) NOT NULL CHECK (cantidad_semestre > 0),
    activo BOOLEAN NOT NULL DEFAULT true,
    {TRAZA},
    UNIQUE (periodo_id, codigo)
);
"""

IMPORTACIONES = """
-- Una sola tabla de cargas para los dos módulos. La regla de «una carga completada
-- por periodo» sigue valiendo para los puntos; el presupuesto puede recargarse en borrador.
ALTER TABLE importaciones
    ADD COLUMN tipo VARCHAR(11) NOT NULL DEFAULT 'PUNTOS'
        CHECK (tipo IN ('PUNTOS', 'PRESUPUESTO'));
DROP INDEX uq_importaciones_completada;
CREATE UNIQUE INDEX uq_importaciones_completada
    ON importaciones (periodo_id) WHERE estado = 'COMPLETADA' AND tipo = 'PUNTOS';
"""

# Sin DELETE en ninguna tabla, igual que el resto del esquema.
PERMISOS = """
GRANT SELECT, INSERT, UPDATE (activo) ON comunidad_microproyectos TO enlace_app;
GRANT SELECT, INSERT ON fondos, aperturas_caja TO enlace_app;
GRANT SELECT, INSERT, UPDATE (hasta, retirado_por, motivo_retiro)
    ON fondo_responsables TO enlace_app;
GRANT SELECT, INSERT, UPDATE ON
    presupuestos_semestrales, vencimientos_cuota, tarifas_transporte, plan_transporte,
    rifas, fondos_periodo, gastos_operativos_config
    TO enlace_app;
"""


def upgrade() -> None:
    for bloque in (CATALOGO, CONFIGURACION, IMPORTACIONES, PERMISOS):
        op.execute(bloque)


def downgrade() -> None:
    raise RuntimeError(
        "Revertir esta migración borraría datos. "
        "Restaura un respaldo en una base nueva (docs/respaldos.md)."
    )
