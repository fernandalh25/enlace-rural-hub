"""Presupuesto, etapa 4: movimientos financieros.

Cuotas por persona, obligaciones, pagos (históricos y de caja), ajustes, rifas por
integrante, comprobantes, ingresos, gastos, reembolsos, asignaciones a fondos, actividades
compartidas con Voluntariado y un solo libro de caja. Ver docs/presupuesto/esquema.md.

Solo agrega tablas, columnas y vistas. Los datos de voluntariado no cambian.
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TRAZA = """
    version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    creado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT now()
"""

# Registro que solo puede ser `true` en una base marcada como demo (ver ENTORNO).
SIMULADO = "simulado BOOLEAN NOT NULL DEFAULT false"

# Anulación: se marca, nunca se borra. Las tres columnas van juntas.
ANULACION = """
    anulado_en TIMESTAMPTZ,
    anulado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    motivo_anulacion VARCHAR(500),
    CHECK ((anulado_en IS NULL) = (anulado_por IS NULL)
           AND (anulado_en IS NULL) = (motivo_anulacion IS NULL))
"""

PRESUPUESTO = """
-- La aprobación de la planeación y el cierre financiero son independientes entre sí y
-- del estado del periodo en Voluntariado.
ALTER TABLE presupuestos_semestrales DROP CONSTRAINT presupuestos_semestrales_estado_check;
ALTER TABLE presupuestos_semestrales
    ADD CONSTRAINT presupuestos_semestrales_estado_check
        CHECK (estado IN ('BORRADOR', 'APROBADO')),
    ADD COLUMN aprobado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    ADD COLUMN aprobado_en TIMESTAMPTZ,
    ADD COLUMN estado_financiero VARCHAR(7) NOT NULL DEFAULT 'ABIERTO'
        CHECK (estado_financiero IN ('ABIERTO', 'CERRADO')),
    ADD COLUMN cerrado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    ADD COLUMN cerrado_en TIMESTAMPTZ,
    ADD CONSTRAINT ck_presupuestos_aprobacion
        CHECK ((estado = 'APROBADO') = (aprobado_en IS NOT NULL)),
    ADD CONSTRAINT ck_presupuestos_cierre
        CHECK ((estado_financiero = 'CERRADO') = (cerrado_en IS NOT NULL));

ALTER TABLE rifas
    ADD COLUMN meta_recaudacion NUMERIC(14,2) CHECK (meta_recaudacion > 0);

ALTER TABLE importaciones DROP CONSTRAINT importaciones_tipo_check;
ALTER TABLE importaciones ADD CONSTRAINT importaciones_tipo_check
    CHECK (tipo IN ('PUNTOS', 'PRESUPUESTO', 'CUOTAS'));
-- La carga histórica de cuotas se hace una sola vez por periodo.
CREATE UNIQUE INDEX uq_importaciones_cuotas
    ON importaciones (periodo_id) WHERE estado = 'COMPLETADA' AND tipo = 'CUOTAS';
"""

ACTIVIDADES = f"""
-- Brigadas y eventos de recaudación. La comparten Voluntariado (lotes de puntos) y
-- Presupuesto (salidas, ingresos y gastos), así nada se registra dos veces.
CREATE TABLE actividades (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL REFERENCES periodos ON DELETE RESTRICT,
    tipo VARCHAR(18) NOT NULL CHECK (tipo IN ('BRIGADA', 'EVENTO_RECAUDACION')),
    nombre VARCHAR(200) NOT NULL CHECK (btrim(nombre) <> ''),
    fecha_inicio DATE NOT NULL,
    fecha_fin DATE NOT NULL,
    estado VARCHAR(10) NOT NULL DEFAULT 'PROGRAMADA'
        CHECK (estado IN ('PROGRAMADA', 'REALIZADA', 'CANCELADA')),
    motivo_cancelacion VARCHAR(500),
    {SIMULADO},
    {TRAZA},
    CHECK (fecha_fin >= fecha_inicio),
    CHECK (estado <> 'CANCELADA' OR motivo_cancelacion IS NOT NULL)
);
CREATE INDEX ix_actividades_periodo_id ON actividades (periodo_id);

ALTER TABLE lotes_movimientos
    ADD COLUMN actividad_id BIGINT REFERENCES actividades ON DELETE RESTRICT;
CREATE INDEX ix_lotes_movimientos_actividad_id ON lotes_movimientos (actividad_id);

-- Una salida por comunidad y actividad. Si una comunidad no llega al mínimo, solo se
-- cancela su salida. La tarifa usada se copia: cambiar la tarifa no cambia lo previsto.
CREATE TABLE salidas_brigada (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actividad_id BIGINT NOT NULL REFERENCES actividades ON DELETE RESTRICT,
    comunidad_id BIGINT NOT NULL REFERENCES comunidades ON DELETE RESTRICT,
    tipo_brigada VARCHAR(6) NOT NULL CHECK (tipo_brigada IN ('SIMPLE', 'DOBLE')),
    plazas SMALLINT NOT NULL CHECK (plazas > 0),
    fecha_salida DATE NOT NULL,
    fecha_regreso DATE NOT NULL,
    participantes SMALLINT CHECK (participantes >= 0),
    estado VARCHAR(10) NOT NULL DEFAULT 'PROGRAMADA'
        CHECK (estado IN ('PROGRAMADA', 'REALIZADA', 'CANCELADA')),
    motivo_cancelacion VARCHAR(500),
    tarifa_id BIGINT NOT NULL REFERENCES tarifas_transporte ON DELETE RESTRICT,
    costo_previsto NUMERIC(14,2) NOT NULL CHECK (costo_previsto >= 0),
    costo_real NUMERIC(14,2) CHECK (costo_real >= 0),
    {SIMULADO},
    {TRAZA},
    UNIQUE (actividad_id, comunidad_id),
    CHECK (fecha_regreso >= fecha_salida),
    CHECK ((tipo_brigada = 'DOBLE') = (fecha_regreso > fecha_salida)),
    CHECK (estado <> 'CANCELADA' OR motivo_cancelacion IS NOT NULL),
    CHECK (costo_real IS NULL OR estado = 'REALIZADA')
);
"""

CUOTAS = f"""
-- La cuota de cada persona en un semestre: ordinaria, especial o de $0.
CREATE TABLE cuotas_asignadas (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_id BIGINT NOT NULL REFERENCES integrantes ON DELETE RESTRICT,
    periodo_id BIGINT NOT NULL
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    tipo VARCHAR(14) NOT NULL
        CHECK (tipo IN ('ORDINARIA', 'ULTIMA_BRIGADA', 'ESPECIAL', 'CUOTA_CERO')),
    monto NUMERIC(14,2) NOT NULL CHECK (monto >= 0),
    motivo VARCHAR(500),
    importacion_id BIGINT REFERENCES importaciones ON DELETE RESTRICT,
    {TRAZA},
    UNIQUE (integrante_id, periodo_id),
    UNIQUE (id, integrante_id, periodo_id),
    CHECK ((tipo = 'CUOTA_CERO') = (monto = 0)),
    CHECK (tipo <> 'ESPECIAL' OR motivo IS NOT NULL)
);
CREATE INDEX ix_cuotas_asignadas_periodo_id ON cuotas_asignadas (periodo_id);

-- Lo que una persona debe pagar, con el periodo en que se originó. No se edita ni se
-- borra: los cambios son ajustes. Una cuota ordinaria tiene una por parcialidad.
CREATE TABLE obligaciones (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_id BIGINT NOT NULL REFERENCES integrantes ON DELETE RESTRICT,
    periodo_id BIGINT NOT NULL
        REFERENCES presupuestos_semestrales (periodo_id) ON DELETE RESTRICT,
    cuota_asignada_id BIGINT NOT NULL,
    concepto VARCHAR(5) NOT NULL DEFAULT 'CUOTA' CHECK (concepto = 'CUOTA'),
    numero SMALLINT NOT NULL CHECK (numero > 0),
    vencimiento_id BIGINT REFERENCES vencimientos_cuota ON DELETE RESTRICT,
    fecha_vencimiento DATE,
    monto NUMERIC(14,2) NOT NULL CHECK (monto > 0),
    importacion_id BIGINT REFERENCES importaciones ON DELETE RESTRICT,
    creado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (cuota_asignada_id, numero),
    UNIQUE (id, integrante_id),
    CONSTRAINT fk_obligaciones_cuota FOREIGN KEY (cuota_asignada_id, integrante_id, periodo_id)
        REFERENCES cuotas_asignadas (id, integrante_id, periodo_id) ON DELETE RESTRICT
);
CREATE INDEX ix_obligaciones_integrante_id ON obligaciones (integrante_id);
"""

COMPROBANTES = f"""
-- Solo los metadatos. Los bytes van en un volumen privado, fuera de Git y de la base.
-- El hash único impide registrar el mismo archivo dos veces.
CREATE TABLE comprobantes (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sha256 CHAR(64) NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{{64}}$'),
    tipo_mime VARCHAR(100) NOT NULL CHECK (tipo_mime IN (
        'application/pdf', 'image/jpeg', 'image/png', 'image/webp')),
    tamano_bytes INTEGER NOT NULL CHECK (tamano_bytes BETWEEN 1 AND 10485760),
    ruta VARCHAR(200) NOT NULL UNIQUE CHECK (ruta ~ '^[a-z0-9/._-]+$' AND ruta !~ '\\.\\.'),
    nombre_original VARCHAR(255),
    integrante_id BIGINT REFERENCES integrantes ON DELETE RESTRICT,
    subido_por BIGINT NOT NULL REFERENCES usuarios ON DELETE RESTRICT,
    {SIMULADO},
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

PAGOS = f"""
-- Dinero recibido de una persona. HISTORICO: viene de una carga, sin fecha ni
-- movimiento de caja. CAJA: tiene fecha y exactamente un movimiento en el libro.
-- El periodo de recepción puede faltar (pago fuera de semestre); nunca se supone.
CREATE TABLE pagos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_id BIGINT NOT NULL REFERENCES integrantes ON DELETE RESTRICT,
    origen VARCHAR(9) NOT NULL CHECK (origen IN ('HISTORICO', 'CAJA')),
    monto NUMERIC(14,2) NOT NULL CHECK (monto > 0),
    fecha DATE,
    periodo_recepcion_id BIGINT REFERENCES periodos ON DELETE RESTRICT,
    numero_origen SMALLINT CHECK (numero_origen > 0),
    referencia VARCHAR(200),
    nota VARCHAR(500),
    importacion_id BIGINT REFERENCES importaciones ON DELETE RESTRICT,
    {SIMULADO},
    creado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    {ANULACION},
    UNIQUE (id, integrante_id),
    UNIQUE (importacion_id, integrante_id, numero_origen),
    CONSTRAINT ck_pagos_origen CHECK (
        CASE origen
            WHEN 'HISTORICO' THEN fecha IS NULL AND importacion_id IS NOT NULL
                AND periodo_recepcion_id IS NOT NULL AND NOT simulado
            ELSE fecha IS NOT NULL AND importacion_id IS NULL AND creado_por IS NOT NULL
                AND numero_origen IS NULL
        END
    )
);
CREATE INDEX ix_pagos_integrante_id ON pagos (integrante_id);

-- Qué parte de un pago cubre qué obligación (de cualquier semestre). Lo no aplicado es
-- saldo a favor. Se anula, no se borra.
CREATE TABLE aplicaciones_pago (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_id BIGINT NOT NULL,
    pago_id BIGINT NOT NULL,
    obligacion_id BIGINT NOT NULL,
    monto NUMERIC(14,2) NOT NULL CHECK (monto > 0),
    importacion_id BIGINT REFERENCES importaciones ON DELETE RESTRICT,
    creado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    {ANULACION},
    CHECK (creado_por IS NOT NULL OR importacion_id IS NOT NULL),
    CONSTRAINT fk_aplicaciones_pago FOREIGN KEY (pago_id, integrante_id)
        REFERENCES pagos (id, integrante_id) ON DELETE RESTRICT,
    CONSTRAINT fk_aplicaciones_obligacion FOREIGN KEY (obligacion_id, integrante_id)
        REFERENCES obligaciones (id, integrante_id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX uq_aplicaciones_vigente
    ON aplicaciones_pago (pago_id, obligacion_id) WHERE anulado_en IS NULL;
CREATE INDEX ix_aplicaciones_pago_obligacion_id ON aplicaciones_pago (obligacion_id);

-- Cambios al saldo de una obligación (redondeo, cancelación, corrección) o de un saldo a
-- favor. `monto` es el cambio con signo; la base comprueba el saldo anterior real.
CREATE TABLE ajustes_financieros (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_id BIGINT NOT NULL,
    obligacion_id BIGINT,
    pago_id BIGINT,
    tipo VARCHAR(13) NOT NULL
        CHECK (tipo IN ('REDONDEO', 'CANCELACION', 'CORRECCION', 'SALDO_A_FAVOR')),
    monto NUMERIC(14,2) NOT NULL CHECK (monto <> 0),
    saldo_anterior NUMERIC(14,2) NOT NULL CHECK (saldo_anterior >= 0),
    saldo_posterior NUMERIC(14,2) NOT NULL CHECK (saldo_posterior >= 0),
    motivo VARCHAR(500) NOT NULL CHECK (btrim(motivo) <> ''),
    importacion_id BIGINT REFERENCES importaciones ON DELETE RESTRICT,
    creado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(obligacion_id, pago_id) = 1),
    CHECK (saldo_posterior = saldo_anterior + monto),
    CHECK (creado_por IS NOT NULL OR importacion_id IS NOT NULL),
    CHECK (tipo NOT IN ('REDONDEO', 'CANCELACION') OR (monto < 0 AND obligacion_id IS NOT NULL)),
    CHECK (tipo <> 'CANCELACION' OR saldo_posterior = 0),
    CHECK ((tipo = 'SALDO_A_FAVOR') = (pago_id IS NOT NULL)),
    CONSTRAINT fk_ajustes_obligacion FOREIGN KEY (obligacion_id, integrante_id)
        REFERENCES obligaciones (id, integrante_id) ON DELETE RESTRICT,
    CONSTRAINT fk_ajustes_pago FOREIGN KEY (pago_id, integrante_id)
        REFERENCES pagos (id, integrante_id) ON DELETE RESTRICT
);
CREATE INDEX ix_ajustes_financieros_integrante_id ON ajustes_financieros (integrante_id);

-- El comprobante que sube un voluntario. Subirlo no paga nada: al validarlo Mesa se crea
-- un solo pago (`pago_id` único).
CREATE TABLE reportes_pago (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integrante_id BIGINT NOT NULL REFERENCES integrantes ON DELETE RESTRICT,
    monto_reportado NUMERIC(14,2) NOT NULL CHECK (monto_reportado > 0),
    fecha_pago DATE NOT NULL,
    referencia VARCHAR(200),
    comprobante_id BIGINT NOT NULL REFERENCES comprobantes ON DELETE RESTRICT,
    estado VARCHAR(9) NOT NULL DEFAULT 'PENDIENTE'
        CHECK (estado IN ('PENDIENTE', 'VALIDADO', 'RECHAZADO')),
    revisado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    revisado_en TIMESTAMPTZ,
    motivo_rechazo VARCHAR(500),
    pago_id BIGINT UNIQUE,
    {SIMULADO},
    {TRAZA},
    CHECK ((estado = 'PENDIENTE') = (revisado_en IS NULL)),
    CHECK ((estado = 'PENDIENTE') = (revisado_por IS NULL)),
    CHECK ((estado = 'VALIDADO') = (pago_id IS NOT NULL)),
    CHECK ((estado = 'RECHAZADO') = (motivo_rechazo IS NOT NULL)),
    CONSTRAINT fk_reportes_pago FOREIGN KEY (pago_id, integrante_id)
        REFERENCES pagos (id, integrante_id) ON DELETE RESTRICT
);
CREATE INDEX ix_reportes_pago_integrante_id ON reportes_pago (integrante_id);

-- Antecedentes de saldo de personas que no están en el padrón del semestre. No suman a
-- ningún total. Al ligarse a un integrante, un saldo a favor se vuelve pago histórico.
CREATE TABLE saldos_historicos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo_id BIGINT NOT NULL REFERENCES periodos ON DELETE RESTRICT,
    nombre_origen VARCHAR(200) NOT NULL CHECK (btrim(nombre_origen) <> ''),
    comunidad_id BIGINT REFERENCES comunidades ON DELETE RESTRICT,
    microproyecto_id BIGINT REFERENCES microproyectos ON DELETE RESTRICT,
    tipo VARCHAR(7) NOT NULL CHECK (tipo IN ('A_FAVOR', 'ADEUDO')),
    monto NUMERIC(14,2) NOT NULL CHECK (monto > 0),
    fila_origen INTEGER,
    situacion VARCHAR(40),
    nota VARCHAR(500),
    integrante_id BIGINT REFERENCES integrantes ON DELETE RESTRICT,
    ligado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    ligado_en TIMESTAMPTZ,
    pago_id BIGINT UNIQUE REFERENCES pagos ON DELETE RESTRICT,
    importacion_id BIGINT NOT NULL REFERENCES importaciones ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (importacion_id, fila_origen),
    CHECK ((integrante_id IS NULL) = (ligado_en IS NULL)),
    CHECK (pago_id IS NULL OR (integrante_id IS NOT NULL AND tipo = 'A_FAVOR'))
);
"""

RIFAS = f"""
-- Compromiso de cada integrante con una rifa. No es una deuda: no vender no suma al
-- saldo de la cuota. El importe entregado se calcula con `ingresos`.
CREATE TABLE rifa_participaciones (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rifa_id BIGINT NOT NULL REFERENCES rifas ON DELETE RESTRICT,
    integrante_id BIGINT NOT NULL REFERENCES integrantes ON DELETE RESTRICT,
    boletos_asignados SMALLINT NOT NULL CHECK (boletos_asignados >= 0),
    boletos_vendidos SMALLINT CHECK (boletos_vendidos >= 0),
    estado VARCHAR(9) NOT NULL DEFAULT 'PENDIENTE'
        CHECK (estado IN ('PENDIENTE', 'PARCIAL', 'CUMPLIDO')),
    -- Cumplido según Mesa, sin detalle de boletos ni ingresos (O26).
    cumplimiento_historico BOOLEAN NOT NULL DEFAULT false,
    importacion_id BIGINT REFERENCES importaciones ON DELETE RESTRICT,
    {TRAZA},
    UNIQUE (rifa_id, integrante_id),
    UNIQUE (id, rifa_id),
    CHECK (NOT cumplimiento_historico OR (estado = 'CUMPLIDO' AND boletos_vendidos IS NULL))
);
CREATE INDEX ix_rifa_participaciones_integrante_id ON rifa_participaciones (integrante_id);
"""

DINERO = f"""
-- Rifas, donativos y ventas de eventos. Los donativos entran a la caja general de
-- Enlace Rural; asignarlos a un fondo es un registro aparte (asignaciones_fondo).
CREATE TABLE ingresos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tipo VARCHAR(12) NOT NULL CHECK (tipo IN ('RIFA', 'DONATIVO', 'VENTA_EVENTO', 'OTRO')),
    monto NUMERIC(14,2) NOT NULL CHECK (monto > 0),
    fecha DATE NOT NULL,
    periodo_id BIGINT REFERENCES periodos ON DELETE RESTRICT,
    descripcion VARCHAR(500) NOT NULL CHECK (btrim(descripcion) <> ''),
    rifa_id BIGINT REFERENCES rifas ON DELETE RESTRICT,
    rifa_participacion_id BIGINT,
    actividad_id BIGINT REFERENCES actividades ON DELETE RESTRICT,
    comprobante_id BIGINT REFERENCES comprobantes ON DELETE RESTRICT,
    {SIMULADO},
    creado_por BIGINT NOT NULL REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    {ANULACION},
    CHECK ((tipo = 'RIFA') = (rifa_id IS NOT NULL)),
    CHECK ((tipo = 'VENTA_EVENTO') = (actividad_id IS NOT NULL)),
    CONSTRAINT fk_ingresos_participacion FOREIGN KEY (rifa_participacion_id, rifa_id)
        REFERENCES rifa_participaciones (id, rifa_id) ON DELETE RESTRICT
);

-- Egresos. Cada gasto se reparte entre fondos, salidas, eventos o gastos operativos;
-- la suma de sus asignaciones es igual al importe (lo comprueba la base al confirmar).
CREATE TABLE gastos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    categoria VARCHAR(21) NOT NULL CHECK (categoria IN (
        'TRANSPORTE', 'PRESUPUESTO_COMUNIDAD', 'PRESUPUESTO_MP', 'REEMBOLSO',
        'ADMINISTRATIVO', 'INSUMOS_EVENTO')),
    monto NUMERIC(14,2) NOT NULL CHECK (monto > 0),
    fecha DATE NOT NULL,
    periodo_id BIGINT REFERENCES periodos ON DELETE RESTRICT,
    descripcion VARCHAR(500) NOT NULL CHECK (btrim(descripcion) <> ''),
    proveedor VARCHAR(200),
    comprobante_id BIGINT REFERENCES comprobantes ON DELETE RESTRICT,
    comprobacion VARCHAR(10) NOT NULL DEFAULT 'PENDIENTE'
        CHECK (comprobacion IN ('PENDIENTE', 'COMPROBADO')),
    comprobado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    comprobado_en TIMESTAMPTZ,
    {SIMULADO},
    {TRAZA},
    {ANULACION},
    CHECK ((comprobacion = 'COMPROBADO') = (comprobado_en IS NOT NULL)),
    CHECK (comprobacion = 'PENDIENTE' OR comprobante_id IS NOT NULL)
);

CREATE TABLE asignaciones_gasto (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    gasto_id BIGINT NOT NULL REFERENCES gastos ON DELETE RESTRICT,
    monto NUMERIC(14,2) NOT NULL CHECK (monto > 0),
    fondo_periodo_id BIGINT REFERENCES fondos_periodo ON DELETE RESTRICT,
    salida_brigada_id BIGINT REFERENCES salidas_brigada ON DELETE RESTRICT,
    actividad_id BIGINT REFERENCES actividades ON DELETE RESTRICT,
    gasto_operativo_id BIGINT REFERENCES gastos_operativos_config ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(fondo_periodo_id, salida_brigada_id, actividad_id,
                        gasto_operativo_id) = 1)
);
CREATE INDEX ix_asignaciones_gasto_gasto_id ON asignaciones_gasto (gasto_id);
CREATE INDEX ix_asignaciones_gasto_fondo_periodo_id ON asignaciones_gasto (fondo_periodo_id);

-- Solicitud de reembolso. APROBADO = comprometido (reserva); al pagarse crea un gasto.
CREATE TABLE reembolsos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    solicitante_id BIGINT NOT NULL REFERENCES integrantes ON DELETE RESTRICT,
    fondo_periodo_id BIGINT NOT NULL REFERENCES fondos_periodo ON DELETE RESTRICT,
    monto NUMERIC(14,2) NOT NULL CHECK (monto > 0),
    concepto VARCHAR(500) NOT NULL CHECK (btrim(concepto) <> ''),
    fecha_gasto DATE NOT NULL,
    comprobante_id BIGINT NOT NULL REFERENCES comprobantes ON DELETE RESTRICT,
    estado VARCHAR(9) NOT NULL DEFAULT 'PENDIENTE'
        CHECK (estado IN ('PENDIENTE', 'APROBADO', 'RECHAZADO', 'PAGADO')),
    revisado_por BIGINT REFERENCES usuarios ON DELETE RESTRICT,
    revisado_en TIMESTAMPTZ,
    motivo_rechazo VARCHAR(500),
    gasto_id BIGINT UNIQUE REFERENCES gastos ON DELETE RESTRICT,
    {SIMULADO},
    {TRAZA},
    CHECK ((estado = 'PENDIENTE') = (revisado_en IS NULL)),
    CHECK ((estado = 'PAGADO') = (gasto_id IS NOT NULL)),
    CHECK ((estado = 'RECHAZADO') = (motivo_rechazo IS NOT NULL))
);
CREATE INDEX ix_reembolsos_fondo_periodo_id ON reembolsos (fondo_periodo_id);

-- Asignación adicional a un fondo, además de la planeada (por ejemplo, un donativo).
-- Con signo: una reasignación entre fondos son dos registros, nunca automáticos.
CREATE TABLE asignaciones_fondo (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fondo_periodo_id BIGINT NOT NULL REFERENCES fondos_periodo ON DELETE RESTRICT,
    monto NUMERIC(14,2) NOT NULL CHECK (monto <> 0),
    origen VARCHAR(12) NOT NULL CHECK (origen IN ('DONATIVO', 'REASIGNACION', 'CORRECCION')),
    ingreso_id BIGINT REFERENCES ingresos ON DELETE RESTRICT,
    motivo VARCHAR(500) NOT NULL CHECK (btrim(motivo) <> ''),
    {SIMULADO},
    creado_por BIGINT NOT NULL REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((origen = 'DONATIVO') = (ingreso_id IS NOT NULL)),
    CHECK (origen <> 'DONATIVO' OR monto > 0)
);
CREATE INDEX ix_asignaciones_fondo_fondo_periodo_id ON asignaciones_fondo (fondo_periodo_id);
"""

CAJA = f"""
-- Libro único de caja. Todo efecto en el efectivo está aquí, y solo aquí.
--   INGRESO: entra a CENTRAL o a la CUSTODIA de alguien (pago o ingreso).
--   EGRESO: sale de CENTRAL o de una CUSTODIA (gasto).
--   ENTREGA / DEVOLUCION: pasa de CENTRAL a la custodia de un responsable y de regreso.
--     No cambia el disponible del fondo: el gasto se cuenta al reportarlo.
-- Una corrección es otro movimiento con `revierte_id`, nunca una edición.
CREATE TABLE movimientos_caja (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fecha DATE NOT NULL,
    periodo_id BIGINT REFERENCES periodos ON DELETE RESTRICT,
    tipo VARCHAR(10) NOT NULL CHECK (tipo IN ('INGRESO', 'EGRESO', 'ENTREGA', 'DEVOLUCION')),
    monto NUMERIC(14,2) NOT NULL CHECK (monto > 0),
    cuenta VARCHAR(8) NOT NULL CHECK (cuenta IN ('CENTRAL', 'CUSTODIA')),
    custodio_id BIGINT REFERENCES integrantes ON DELETE RESTRICT,
    fondo_periodo_id BIGINT REFERENCES fondos_periodo ON DELETE RESTRICT,
    pago_id BIGINT REFERENCES pagos ON DELETE RESTRICT,
    ingreso_id BIGINT REFERENCES ingresos ON DELETE RESTRICT,
    gasto_id BIGINT REFERENCES gastos ON DELETE RESTRICT,
    revierte_id BIGINT UNIQUE REFERENCES movimientos_caja ON DELETE RESTRICT,
    referencia VARCHAR(200),
    comprobante_id BIGINT REFERENCES comprobantes ON DELETE RESTRICT,
    nota VARCHAR(500),
    {SIMULADO},
    creado_por BIGINT NOT NULL REFERENCES usuarios ON DELETE RESTRICT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (revierte_id <> id),
    CHECK ((cuenta = 'CUSTODIA') = (custodio_id IS NOT NULL)),
    CONSTRAINT ck_movimientos_origen CHECK (
        CASE tipo
            WHEN 'INGRESO' THEN num_nonnulls(pago_id, ingreso_id) = 1 AND gasto_id IS NULL
            WHEN 'EGRESO' THEN gasto_id IS NOT NULL AND num_nonnulls(pago_id, ingreso_id) = 0
            ELSE cuenta = 'CUSTODIA' AND fondo_periodo_id IS NOT NULL
                AND num_nonnulls(pago_id, ingreso_id, gasto_id) = 0
        END
    )
);
CREATE UNIQUE INDEX uq_movimientos_pago ON movimientos_caja (pago_id)
    WHERE revierte_id IS NULL;
CREATE UNIQUE INDEX uq_movimientos_ingreso ON movimientos_caja (ingreso_id)
    WHERE revierte_id IS NULL;
CREATE UNIQUE INDEX uq_movimientos_gasto ON movimientos_caja (gasto_id)
    WHERE revierte_id IS NULL;
CREATE INDEX ix_movimientos_caja_fecha ON movimientos_caja (fecha);

-- La misma clave con el mismo contenido devuelve la respuesta guardada; con otro
-- contenido, la API responde 409. Evita registrar dos veces un pago o un gasto.
CREATE TABLE claves_idempotencia (
    usuario_id BIGINT NOT NULL REFERENCES usuarios ON DELETE RESTRICT,
    clave UUID NOT NULL,
    operacion VARCHAR(60) NOT NULL,
    hash_solicitud CHAR(64) NOT NULL,
    estado_http SMALLINT NOT NULL,
    respuesta JSONB NOT NULL,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (usuario_id, clave)
);
"""

# Reglas que dependen de varias filas. Corren al confirmar la transacción (DEFERRED),
# así un servicio puede crear el gasto y sus asignaciones en cualquier orden.
REGLAS = """
-- Saldo de una obligación: monto + ajustes − aplicaciones vigentes.
CREATE FUNCTION saldo_obligacion(p_obligacion BIGINT) RETURNS NUMERIC
LANGUAGE sql STABLE AS $$
    SELECT o.monto
        + COALESCE((SELECT sum(a.monto) FROM ajustes_financieros a
                    WHERE a.obligacion_id = o.id), 0)
        - COALESCE((SELECT sum(ap.monto) FROM aplicaciones_pago ap
                    WHERE ap.obligacion_id = o.id AND ap.anulado_en IS NULL), 0)
    FROM obligaciones o WHERE o.id = p_obligacion
$$;

-- Saldo a favor de un pago: monto + ajustes − aplicaciones vigentes (0 si está anulado).
CREATE FUNCTION saldo_pago(p_pago BIGINT) RETURNS NUMERIC
LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN p.anulado_en IS NOT NULL THEN 0 ELSE p.monto
        + COALESCE((SELECT sum(a.monto) FROM ajustes_financieros a WHERE a.pago_id = p.id), 0)
        - COALESCE((SELECT sum(ap.monto) FROM aplicaciones_pago ap
                    WHERE ap.pago_id = p.id AND ap.anulado_en IS NULL), 0) END
    FROM pagos p WHERE p.id = p_pago
$$;

-- Las funciones que bloquean filas (FOR UPDATE) corren como el propietario: así la API
-- no necesita permiso de UPDATE sobre obligaciones ni pagos.

-- Un ajuste guarda el saldo anterior real: se comprueba con la fila bloqueada.
CREATE FUNCTION verificar_saldo_anterior() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    actual NUMERIC;
BEGIN
    IF NEW.obligacion_id IS NOT NULL THEN
        PERFORM 1 FROM obligaciones WHERE id = NEW.obligacion_id FOR UPDATE;
        actual := saldo_obligacion(NEW.obligacion_id);
    ELSE
        PERFORM 1 FROM pagos WHERE id = NEW.pago_id FOR UPDATE;
        actual := saldo_pago(NEW.pago_id);
    END IF;
    IF actual IS DISTINCT FROM NEW.saldo_anterior THEN
        RAISE EXCEPTION 'El saldo anterior del ajuste (%) no coincide con el saldo actual (%)',
            NEW.saldo_anterior, actual USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER tg_ajustes_saldo_anterior BEFORE INSERT ON ajustes_financieros
    FOR EACH ROW EXECUTE FUNCTION verificar_saldo_anterior();

-- Ninguna obligación puede quedar pagada de más ni un pago aplicado de más.
CREATE FUNCTION verificar_saldos_no_negativos() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NEW.obligacion_id IS NOT NULL THEN
        PERFORM 1 FROM obligaciones WHERE id = NEW.obligacion_id FOR UPDATE;
        IF saldo_obligacion(NEW.obligacion_id) < 0 THEN
            RAISE EXCEPTION 'La obligación % quedaría con saldo negativo', NEW.obligacion_id
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    IF NEW.pago_id IS NOT NULL THEN
        PERFORM 1 FROM pagos WHERE id = NEW.pago_id FOR UPDATE;
        IF saldo_pago(NEW.pago_id) < 0 THEN
            RAISE EXCEPTION 'El pago % quedaría aplicado de más', NEW.pago_id
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER tg_aplicaciones_saldos AFTER INSERT ON aplicaciones_pago
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verificar_saldos_no_negativos();
CREATE CONSTRAINT TRIGGER tg_ajustes_saldos AFTER INSERT ON ajustes_financieros
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verificar_saldos_no_negativos();

-- Un pago anulado no puede seguir aplicado.
CREATE FUNCTION verificar_pago_anulado() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.anulado_en IS NOT NULL AND EXISTS (
        SELECT 1 FROM aplicaciones_pago WHERE pago_id = NEW.id AND anulado_en IS NULL
    ) THEN
        RAISE EXCEPTION 'Anula primero las aplicaciones del pago %', NEW.id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER tg_pagos_anulado AFTER UPDATE OF anulado_en ON pagos
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verificar_pago_anulado();

-- Un pago de caja, un ingreso y un gasto tienen exactamente un movimiento vigente; un
-- pago histórico no tiene ninguno.
CREATE FUNCTION verificar_movimiento_caja() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    columna text := TG_ARGV[0];
    n integer;
BEGIN
    -- Los campos de NEW dependen de la tabla: se leen solo en la rama que corresponde.
    IF TG_TABLE_NAME = 'pagos' THEN
        IF NEW.origen = 'HISTORICO' THEN
            RETURN NULL;
        END IF;
    END IF;
    EXECUTE format('SELECT count(*) FROM movimientos_caja WHERE %I = $1 AND revierte_id IS NULL',
                   columna) INTO n USING NEW.id;
    IF n <> 1 THEN
        RAISE EXCEPTION '% % necesita su movimiento de caja', TG_TABLE_NAME, NEW.id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER tg_pagos_movimiento AFTER INSERT ON pagos
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verificar_movimiento_caja('pago_id');
CREATE CONSTRAINT TRIGGER tg_ingresos_movimiento AFTER INSERT ON ingresos
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verificar_movimiento_caja('ingreso_id');
CREATE CONSTRAINT TRIGGER tg_gastos_movimiento AFTER INSERT ON gastos
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verificar_movimiento_caja('gasto_id');

CREATE FUNCTION verificar_pago_de_caja() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.pago_id IS NOT NULL
       AND (SELECT origen FROM pagos WHERE id = NEW.pago_id) <> 'CAJA' THEN
        RAISE EXCEPTION 'Un pago histórico no tiene movimiento de caja'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.revierte_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM movimientos_caja o
        WHERE o.id = NEW.revierte_id AND o.revierte_id IS NULL AND o.tipo = NEW.tipo
          AND o.monto = NEW.monto AND o.cuenta = NEW.cuenta
          AND o.custodio_id IS NOT DISTINCT FROM NEW.custodio_id
          AND o.fondo_periodo_id IS NOT DISTINCT FROM NEW.fondo_periodo_id
          AND o.pago_id IS NOT DISTINCT FROM NEW.pago_id
          AND o.ingreso_id IS NOT DISTINCT FROM NEW.ingreso_id
          AND o.gasto_id IS NOT DISTINCT FROM NEW.gasto_id
    ) THEN
        RAISE EXCEPTION 'Un reverso copia el movimiento original, que no puede ser otro reverso'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER tg_movimientos_origen BEFORE INSERT ON movimientos_caja
    FOR EACH ROW EXECUTE FUNCTION verificar_pago_de_caja();

-- La suma de las asignaciones de un gasto vigente es igual a su importe.
CREATE FUNCTION verificar_asignaciones_gasto() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    gasto BIGINT;
BEGIN
    IF TG_TABLE_NAME = 'gastos' THEN
        gasto := NEW.id;
    ELSE
        gasto := NEW.gasto_id;
    END IF;
    IF EXISTS (
        SELECT 1 FROM gastos g
        WHERE g.id = gasto AND g.anulado_en IS NULL
          AND g.monto <> COALESCE((SELECT sum(a.monto) FROM asignaciones_gasto a
                                   WHERE a.gasto_id = g.id), 0)
    ) THEN
        RAISE EXCEPTION 'Las asignaciones del gasto % no suman su importe', gasto
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER tg_gastos_asignaciones AFTER INSERT OR UPDATE OF monto ON gastos
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verificar_asignaciones_gasto();
CREATE CONSTRAINT TRIGGER tg_asignaciones_gasto AFTER INSERT ON asignaciones_gasto
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verificar_asignaciones_gasto();

-- Un donativo no se puede asignar a fondos por más de lo que se recibió.
CREATE FUNCTION verificar_donativo_asignado() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.ingreso_id IS NOT NULL AND (
        SELECT i.tipo <> 'DONATIVO' OR i.anulado_en IS NOT NULL
            OR i.monto < (SELECT sum(a.monto) FROM asignaciones_fondo a
                          WHERE a.ingreso_id = i.id)
        FROM ingresos i WHERE i.id = NEW.ingreso_id
    ) THEN
        RAISE EXCEPTION 'El donativo % no alcanza para esta asignación', NEW.ingreso_id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER tg_asignaciones_fondo_donativo AFTER INSERT ON asignaciones_fondo
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verificar_donativo_asignado();
"""

# Los registros simulados solo existen en la base de demo, que el script de la demo marca
# con `ALTER DATABASE ... SET enlace.entorno = 'demo'`. En la base real fallan siempre.
ENTORNO = """
CREATE FUNCTION exigir_entorno_demo() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.simulado AND current_setting('enlace.entorno', true) IS DISTINCT FROM 'demo' THEN
        RAISE EXCEPTION 'Solo la base de demo acepta registros simulados'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
DO $$
DECLARE
    tabla text;
BEGIN
    FOREACH tabla IN ARRAY ARRAY[
        'actividades', 'salidas_brigada', 'comprobantes', 'pagos', 'reportes_pago',
        'ingresos', 'gastos', 'reembolsos', 'asignaciones_fondo', 'movimientos_caja'
    ] LOOP
        EXECUTE format(
            'CREATE TRIGGER tg_%s_simulado BEFORE INSERT OR UPDATE OF simulado ON %I '
            'FOR EACH ROW EXECUTE FUNCTION exigir_entorno_demo()', tabla, tabla);
    END LOOP;
END $$;
"""

VISTAS = """
-- Saldos calculados, nunca guardados. `pendiente` > 0 es adeudo.
CREATE VIEW saldos_obligaciones AS
SELECT
    o.id AS obligacion_id,
    o.integrante_id,
    o.periodo_id,
    o.cuota_asignada_id,
    o.numero,
    o.fecha_vencimiento,
    o.monto,
    COALESCE(aj.total, 0) AS ajustes,
    COALESCE(ap.total, 0) AS pagado,
    o.monto + COALESCE(aj.total, 0) - COALESCE(ap.total, 0) AS pendiente
FROM obligaciones o
LEFT JOIN (SELECT obligacion_id, sum(monto) AS total FROM ajustes_financieros
           WHERE obligacion_id IS NOT NULL GROUP BY obligacion_id) aj
    ON aj.obligacion_id = o.id
LEFT JOIN (SELECT obligacion_id, sum(monto) AS total FROM aplicaciones_pago
           WHERE anulado_en IS NULL GROUP BY obligacion_id) ap
    ON ap.obligacion_id = o.id;

-- `disponible` es el saldo a favor que deja cada pago (0 si está anulado).
CREATE VIEW saldos_pagos AS
SELECT
    p.id AS pago_id,
    p.integrante_id,
    p.origen,
    p.periodo_recepcion_id,
    p.fecha,
    p.monto,
    p.anulado_en IS NOT NULL AS anulado,
    COALESCE(aj.total, 0) AS ajustes,
    COALESCE(ap.total, 0) AS aplicado,
    CASE WHEN p.anulado_en IS NOT NULL THEN 0
         ELSE p.monto + COALESCE(aj.total, 0) - COALESCE(ap.total, 0) END AS disponible
FROM pagos p
LEFT JOIN (SELECT pago_id, sum(monto) AS total FROM ajustes_financieros
           WHERE pago_id IS NOT NULL GROUP BY pago_id) aj
    ON aj.pago_id = p.id
LEFT JOIN (SELECT pago_id, sum(monto) AS total FROM aplicaciones_pago
           WHERE anulado_en IS NULL GROUP BY pago_id) ap
    ON ap.pago_id = p.id;
"""

PERMISOS = """
GRANT SELECT ON saldos_obligaciones, saldos_pagos TO enlace_app;
GRANT EXECUTE ON FUNCTION saldo_obligacion(BIGINT), saldo_pago(BIGINT) TO enlace_app;

-- Historial: se consulta y se agrega, pero no se modifica.
GRANT SELECT, INSERT ON
    obligaciones, ajustes_financieros, comprobantes, saldos_historicos, claves_idempotencia,
    asignaciones_gasto, asignaciones_fondo, movimientos_caja
    TO enlace_app;
GRANT SELECT, INSERT, UPDATE ON
    actividades, salidas_brigada, cuotas_asignadas, rifa_participaciones
    TO enlace_app;

-- Solo cambian el estado, la revisión o la anulación.
GRANT SELECT, INSERT, UPDATE (anulado_en, anulado_por, motivo_anulacion)
    ON pagos, aplicaciones_pago, ingresos TO enlace_app;
GRANT SELECT, INSERT, UPDATE (estado, revisado_por, revisado_en, motivo_rechazo, pago_id,
                              version, actualizado_por, actualizado_en)
    ON reportes_pago TO enlace_app;
GRANT SELECT, INSERT, UPDATE (estado, revisado_por, revisado_en, motivo_rechazo, gasto_id,
                              version, actualizado_por, actualizado_en)
    ON reembolsos TO enlace_app;
GRANT SELECT, INSERT, UPDATE (comprobante_id, comprobacion, comprobado_por, comprobado_en,
                              descripcion, proveedor, anulado_en, anulado_por,
                              motivo_anulacion, version, actualizado_por, actualizado_en)
    ON gastos TO enlace_app;
GRANT SELECT, INSERT, UPDATE (integrante_id, ligado_por, ligado_en, pago_id)
    ON saldos_historicos TO enlace_app;
"""


def upgrade() -> None:
    for bloque in (
        PRESUPUESTO, ACTIVIDADES, CUOTAS, COMPROBANTES, PAGOS, RIFAS, DINERO, CAJA,
        REGLAS, ENTORNO, VISTAS, PERMISOS,
    ):
        op.execute(bloque)


def downgrade() -> None:
    raise RuntimeError(
        "Revertir esta migración borraría datos. "
        "Restaura un respaldo en una base nueva (docs/respaldos.md)."
    )
