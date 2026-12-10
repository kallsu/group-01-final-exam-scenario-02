CREATE TABLE ingestion_trace_events (
    trace_event_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trace_id       UUID NOT NULL,
    event_id       UUID,
    stage          TEXT NOT NULL
                   CHECK (stage IN (
                       'mqtt_received',
                       'message_validated',
                       'message_rejected',
                       'queue_enqueued',
                       'queue_enqueue_failed',
                       'transform_started',
                       'transform_succeeded',
                       'transform_failed',
                       'database_write_started',
                       'database_inserted',
                       'database_duplicate',
                       'database_write_failed'
                   )),
    outcome        TEXT NOT NULL
                   CHECK (outcome IN (
                       'started',
                       'succeeded',
                       'rejected',
                       'duplicate',
                       'failed'
                   )),
    occurred_at    TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    device_id      TEXT,
    worker_name    TEXT,
    duration_ms    BIGINT CHECK (duration_ms IS NULL OR duration_ms >= 0),
    error_type     TEXT,
    error_message  TEXT,
    details        JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX ix_ingestion_trace_event_time
    ON ingestion_trace_events (event_id, occurred_at);

CREATE INDEX ix_ingestion_trace_id_time
    ON ingestion_trace_events (trace_id, occurred_at);


CREATE TABLE telemetry_events (
    event_id      UUID PRIMARY KEY,
    device_id     TEXT NOT NULL,
    metric        TEXT NOT NULL
                  CHECK (metric IN ('temperature', 'pm25', 'smoke', 'leak')),
    observed_at   TIMESTAMPTZ NOT NULL,
    received_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    numeric_value NUMERIC,
    boolean_value BOOLEAN,
    unit          TEXT,
    raw_event     JSONB NOT NULL,

    CHECK (
        (
            metric IN ('temperature', 'pm25')
            AND numeric_value IS NOT NULL
            AND boolean_value IS NULL
        )
        OR
        (
            metric IN ('smoke', 'leak')
            AND numeric_value IS NULL
            AND boolean_value IS NOT NULL
        )
    )
);

CREATE INDEX ix_telemetry_device_metric_time
    ON telemetry_events (device_id, metric, observed_at DESC);

CREATE TABLE IF NOT EXISTS device_registrations (
    device_id TEXT PRIMARY KEY,
    registered_at TIMESTAMPTZ NOT NULL DEFAULT now()
);


CREATE TABLE IF NOT EXISTS factory_raw_events (
    event_id    TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL,
    device_id   TEXT NOT NULL,
    topic       TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    raw_payload JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_factory_raw_run_time
    ON factory_raw_events (run_id, observed_at DESC);

CREATE TABLE IF NOT EXISTS factory_telemetry_events (
    event_id          TEXT PRIMARY KEY,
    run_id            TEXT NOT NULL,
    device_id         TEXT NOT NULL,
    sensor_field      TEXT NOT NULL,
    observed_at       TIMESTAMPTZ NOT NULL,
    received_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    input_numeric     NUMERIC,
    input_text        TEXT,
    input_unit        TEXT,
    processed_value   TEXT NOT NULL,
    processed_numeric NUMERIC,
    processed_unit    TEXT NOT NULL,
    status            TEXT NOT NULL,
    rule_id           TEXT,
    rule_triggered    BOOLEAN NOT NULL DEFAULT FALSE,
    reported_state    TEXT,
    simulated_effect  TEXT,
    effect_numeric    NUMERIC,
    effect_unit       TEXT
);

CREATE INDEX IF NOT EXISTS ix_factory_telemetry_run_device_time
    ON factory_telemetry_events (run_id, device_id, observed_at DESC);

CREATE TABLE IF NOT EXISTS factory_machine_state (
    run_id                TEXT NOT NULL,
    device_id             TEXT NOT NULL,
    temperature_deg_c     NUMERIC NOT NULL DEFAULT 75,
    cooling_fan           TEXT NOT NULL DEFAULT 'off',
    vibration_mm_s        NUMERIC NOT NULL DEFAULT 4,
    machine_control       TEXT NOT NULL DEFAULT 'normal',
    speed_rpm             INTEGER NOT NULL DEFAULT 100,
    machine_status        TEXT NOT NULL DEFAULT 'normal',
    warning_alarm         TEXT NOT NULL DEFAULT 'off',
    fault_warning_visible BOOLEAN NOT NULL DEFAULT FALSE,
    production_count      INTEGER NOT NULL DEFAULT 0,
    target_count          INTEGER NOT NULL DEFAULT 100,
    conveyor_control      TEXT NOT NULL DEFAULT 'running',
    throughput_items_min  INTEGER NOT NULL DEFAULT 25,
    link_state            TEXT NOT NULL DEFAULT 'online',
    stale_alert_visible   BOOLEAN NOT NULL DEFAULT FALSE,
    last_event_id         TEXT,
    last_command_id       TEXT,
    last_simulated_effect TEXT,
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, device_id)
);

CREATE TABLE IF NOT EXISTS factory_maintenance_records (
    record_id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id          TEXT NOT NULL,
    device_id       TEXT NOT NULL,
    maintenance_id  TEXT NOT NULL,
    source_event_id TEXT NOT NULL,
    link_state      TEXT NOT NULL,
    recorded_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, device_id, maintenance_id)
);

CREATE TABLE IF NOT EXISTS factory_command_events (
    state_event_id   TEXT PRIMARY KEY,
    command_event_id TEXT NOT NULL,
    run_id           TEXT NOT NULL,
    device_id        TEXT NOT NULL,
    command          TEXT NOT NULL,
    actuator_type    TEXT NOT NULL,
    reported_state   TEXT NOT NULL,
    simulated_effect TEXT NOT NULL,
    effect_value     TEXT NOT NULL,
    effect_unit      TEXT NOT NULL,
    observed_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS factory_ingestion_audit (
    audit_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      TEXT NOT NULL,
    event_id    TEXT,
    device_id   TEXT,
    outcome     TEXT NOT NULL
                CHECK (outcome IN ('accepted', 'rejected', 'duplicate', 'sql_write_failed', 'replayed')),
    reason      TEXT,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS factory_fault_flags (
    flag_name     TEXT PRIMARY KEY,
    enabled       BOOLEAN NOT NULL DEFAULT FALSE,
    target_run_id TEXT,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
