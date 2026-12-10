-- Read-only raw inspection query by source event_id (interfaces.raw_inspection)
-- Substitute :event_id when running via psql -v event_id='s02-trace-01'
SELECT event_id, run_id, device_id, topic, observed_at, received_at, raw_payload
FROM factory_raw_events
WHERE event_id = :'event_id';

-- Read-only processed SQL inspection query by source event_id (interfaces.sql_inspection)
-- Returns typed input separately from processed_value, unit, status, reported_state, effect and timestamp
SELECT event_id,
       run_id,
       device_id,
       sensor_field,
       input_numeric,
       input_text,
       input_unit,
       processed_value,
       processed_unit,
       status,
       rule_id,
       rule_triggered,
       reported_state,
       simulated_effect,
       effect_numeric,
       effect_unit,
       observed_at
FROM factory_telemetry_events
WHERE event_id = :'event_id';

-- Read-only rejection / duplicate / write-failure audit lookup by event_id
SELECT audit_id, run_id, event_id, device_id, outcome, reason, occurred_at
FROM factory_ingestion_audit
WHERE event_id = :'event_id'
ORDER BY audit_id ASC;

-- Read-only machine state and retained maintenance lookup by run_id and device_id
SELECT s.run_id,
       s.device_id,
       s.temperature_deg_c,
       s.cooling_fan,
       s.vibration_mm_s,
       s.machine_control,
       s.speed_rpm,
       s.machine_status,
       s.warning_alarm,
       s.fault_warning_visible,
       s.production_count,
       s.conveyor_control,
       s.throughput_items_min,
       s.link_state,
       s.stale_alert_visible,
       COALESCE(array_agg(m.maintenance_id ORDER BY m.recorded_at) FILTER (WHERE m.maintenance_id IS NOT NULL), '{}') AS maintenance_ids
FROM factory_machine_state s
LEFT JOIN factory_maintenance_records m
  ON m.run_id = s.run_id AND m.device_id = s.device_id
WHERE s.run_id = :'run_id'
GROUP BY s.run_id, s.device_id
ORDER BY s.device_id;
