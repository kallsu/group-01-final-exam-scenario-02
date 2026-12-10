# Scenario S02 · Factory Management

Draft for Academic Affairs. Follow the assessment instructions published by the Course Leader for the actual submission and controlled exam.

The source baseline is the IoT Lesson 11 practical at course repository commit `c12a023caf30fb917d59215850617c53470d53b1`. It supplies simulated devices, Gateway, ingestion, PostgreSQL, FastAPI and the web dashboard. The added files support Scenario S02 evidence and CI, and the optional broker overlay changes only the application-side MQTT connection and topic namespace. The [scenario](SCENARIO.md) identifies the prototype work.

## Start the stack

Run from this repository root. Use Docker with Compose v2, Python 3.12 and Node 22 for the supplied checks. The [Compose file](compose.yaml) builds the [simulator](Dockerfile), [API](backend-api/Dockerfile), [ingestion](ingestion/Dockerfile) and [frontend](frontend-web/Dockerfile). It starts the Gateway, simulator, local broker, PostgreSQL and web/API services. Published MQTT, API and web endpoints bind to loopback by default. [Group settings](group.yml) record the defaults and the [workflow guide](GITHUB-ACTIONS.md) gives the test commands. Keep the settings and documented commands aligned when customising the interface.

```sh
docker compose up --build --wait
docker compose ps
docker compose exec postgres pg_isready -U telemetry -d telemetry
docker compose exec public-broker mosquitto_pub -h localhost -t healthcheck -m ok
```

Open [the API readiness endpoint](http://127.0.0.1:18000/api/v1/health) and [the dashboard](http://127.0.0.1:18080/).

If startup fails, check `docker compose ps` and `docker compose logs gateway ingestion postgres backend`. Check the port mappings and use the browser's API requests to distinguish an empty history from a failed read. Restart with `docker compose down` followed by the startup command. This retains SQL data. For a disposable test, start with `docker compose -p s02-replay up --build --wait` and finish with `docker compose -p s02-replay down --volumes`. This erases that test project's database.

## Seed synthetic data

These instructions exercise the Lesson 11 baseline.

PostgreSQL init and backend startup apply the [migrations](database/). Use **Device registration** to register `t1` and `ac1`. Wait for Gateway activation and temperature history.

To test ingestion at the Gateway output boundary, publish [the baseline temperature fixture](fixtures/baseline-temperature.json) using a fresh event UUID and current Unix timestamp in a temporary copy. On Linux or macOS a local MQTT client can publish using the following command. On Windows use the same client options with PowerShell syntax.

```sh
mosquitto_pub -h 127.0.0.1 -p 11883 -q 1 -t my-house/gw/out -f reading.json
```

## Inspect readings and actuator state

Use the dashboard ON/OFF controls to check the reported actuator state, freshness and Environment feedback. The [OpenAPI page](http://127.0.0.1:18000/api/doc) documents registration and actuator endpoints. Use `GET /api/v1/actuators` to inspect status and `POST /api/v1/actuators/ac1/commands` with `{"command":"set_power","value":true}` to send the baseline command.

```sh
docker compose exec postgres psql -U telemetry -d telemetry
```

In the SQL client, substitute the emitted UUID for the example UUID in both queries.

```sql
SELECT event_id, raw_event FROM telemetry_events
WHERE event_id = 'b57c2762-e14a-40c5-96b1-7dc765304841';
SELECT event_id, metric, numeric_value, unit, observed_at FROM telemetry_events
WHERE event_id = 'b57c2762-e14a-40c5-96b1-7dc765304841';
```

The baseline stores the raw JSON envelope and transformed fields on the same PostgreSQL row. Read history at `GET /api/v1/telemetry?device_id=synthetic-probe` and traces at `GET /api/v1/traces?event_id=<UUID>`. Refresh the dashboard and inspect the temperature history. The default history window is five minutes. To observe the end-to-end device path, register `t1` and use its Gateway-generated event ID from the history endpoint instead of injecting directly at the output.

## External MQTT baseline test

Use the provided [external overlay](compose.external.yaml) in a disposable project with simulated devices and synthetic readings. Use a fresh unpredictable alphanumeric run ID for each attempt. The Gateway, ingestion and control publisher use unique run-prefixed client IDs, broker `test.mosquitto.org:1883` and QoS 1. The application input and output are `iot-class/<run-id>/gw/in` and `iot-class/<run-id>/gw/out`. Keep credentials, protected data and physical equipment off the public broker. The public connection is a test transport.

Stop the default stack to free the ports. Run these POSIX shell commands, or set `$env:IOT_RUN_ID` to a random value in PowerShell and use the equivalent environment variable expansion.

```sh
export IOT_RUN_ID="$(python -c 'import uuid; print(uuid.uuid4().hex)')"
docker compose -p s02-external -f compose.yaml -f compose.external.yaml up --build --wait
mosquitto_sub -h test.mosquitto.org -p 1883 -i "observe-${IOT_RUN_ID}" -q 1 -t "iot-class/${IOT_RUN_ID}/gw/out" -v
```

With the independent subscriber running, register `t1` and wait for its telemetry envelope. Match an observed UUID to the raw JSON, typed SQL and dashboard API results using the queries above. In a second terminal, a direct ingestion probe can publish a fresh fixture with `mosquitto_pub -h test.mosquitto.org -p 1883 -i "inject-${IOT_RUN_ID}" -q 1 -t "iot-class/${IOT_RUN_ID}/gw/out" -f reading.json`. Identify which observations came from the Gateway and which came from the injector. Record broker, topic, UUID, raw/SQL/UI results and limitations in group-answer YAML. Stop the independent subscriber and run `docker compose -p s02-external -f compose.yaml -f compose.external.yaml down --volumes` at the end of this disposable test. The local CI run uses the local broker.

## Factory Management transport

For the assessed prototype, adapt the application-side transport to `test.mosquitto.org:1883` with QoS 1 and UTF-8 JSON. Set a fresh synthetic run ID and use `128-354/s02/{run_id}/telemetry/{device_id}`, `128-354/s02/{run_id}/command/{device_id}` and `128-354/s02/{run_id}/state/{device_id}`. Assign each participant a distinct `s02-{run_id}-{role}` client ID. Use the observer role to subscribe independently to the scoped topics and record topic, timestamp, payload and event ID. The external baseline above continues to use its `iot-class/<run-id>/gw/out` topic.

Document the prototype injection, raw and processed lookups, 390 px browser view, authorised command, separate reported state referencing the command ID, and run-scoped reset. Use the [synthetic cases](fixtures/scenario-cases.yml) and preserve the observables when adapting the baseline.

## Project materials

- [Simulator configuration](configurations/) and source for [devices](devices/), [sensors](sensors/), [actuators](actuators/), [Environment](environment/), [Gateway](gateway/), [ingestion](ingestion/), [API](backend-api/) and [dashboard](frontend-web/)

- [Student guide](STUDENT-GUIDE.md), [scenario stories](SCENARIO.md), [synthetic cases](fixtures/scenario-cases.yml) and [rubric](RUBRIC.md)
- [AI evidence guide](AI-EVIDENCE.md) and [YAML schemas and examples](template/)
- [GitHub Actions guide](GITHUB-ACTIONS.md), [PR workflow](.github/workflows/check-project.yml) and [merge workflow](.github/workflows/build-submission.yml)
- [Device dependencies](requirements.txt), [API dependencies](backend-api/requirements.txt), [ingestion dependencies](ingestion/requirements.txt), [CI dependencies](requirements-ci.txt) and [baseline tests](tests/)
- [Student validation](tools/validate.py) and [build, runtime and ZIP command](tools/project.py). The merge generates `evidence/run.yml`, `evidence/runtime.yml` and `evidence/tests.yml`.

## Scenario S02 Factory Management interfaces and verification

### 1. Assessed external MQTT clean start (`test.mosquitto.org:1883`)

Generate a fresh unpredictable `S02_RUN_ID`, start the stack with `compose.s02.yaml`, and open an independent observer (`s02-{run_id}-observer`):

```sh
export S02_RUN_ID="run$(python -c 'import uuid; print(uuid.uuid4().hex[:12])')"
docker compose -p s02-clean -f compose.yaml -f compose.s02.yaml up --build --wait
python tools/s02_cli.py --external observe --run-id "$S02_RUN_ID"
```

### 2. Simulator injection (`interfaces.simulator_injection`)

Inject any case from `fixtures/scenario-cases.yml` (preserving `event_id` and `device_id`, or `--fresh-id` for reruns):

```sh
python tools/s02_cli.py --external inject --case S02-C20 --run-id "$S02_RUN_ID"
```

### 3. Read-only raw and processed SQL lookups (`interfaces.raw_inspection` and `interfaces.sql_inspection`)

```sh
docker compose -p s02-clean exec -T postgres psql -U telemetry -d telemetry -v event_id="s02-trace-01" -v run_id="$S02_RUN_ID" -f /dev/stdin < database/queries_s02.sql
```

Or query directly:

```sql
SELECT event_id, run_id, device_id, observed_at, raw_payload FROM factory_raw_events WHERE event_id = 's02-trace-01';
SELECT event_id, device_id, sensor_field, input_numeric, input_unit, processed_value, processed_unit, status, reported_state, simulated_effect, observed_at FROM factory_telemetry_events WHERE event_id = 's02-trace-01';
```

### 4. Smartphone 390 px dashboard and JSON data endpoint (`interfaces.dashboard_page` and `interfaces.dashboard_data`)

- Browser page: `http://127.0.0.1:18080/#factory-s02` (verify in DevTools responsive mode at `390 x 844 px`).
- JSON data endpoints:
  - `GET http://127.0.0.1:18000/api/v1/s02/events/s02-trace-01`
  - `GET http://127.0.0.1:18000/api/v1/s02/machines?run_id=<S02_RUN_ID>`

### 5. Authorised command and correlated state transport (`interfaces.command_transport` and `interfaces.state_transport`)

- Command topic: `128-354/s02/{run_id}/command/{device_id}` (QoS 1, UTF-8 JSON, `operator` role required; `viewer` is denied with HTTP 403 before publish; `stale` link is denied with HTTP 409 before publish).
- Reported state topic: `128-354/s02/{run_id}/state/{device_id}` containing `command_event_id`, `reported_state`, `simulated_effect`, `effect_value`, and `effect_unit` (publish timeout 2 s; UI refresh 3 s).

```sh
python tools/s02_cli.py command --run-id "$S02_RUN_ID" --device MACHINE-01 --command "start fan" --role operator --event-id s02-command-01
python tools/s02_cli.py command --run-id "$S02_RUN_ID" --device MACHINE-01 --command "start fan" --role viewer
```

### 6. Scoped reset and failure recovery (`interfaces.reset` and `F-01` to `F-04`)

```sh
# Scoped reset clears ONLY the specified run_id, restores fault flags, and seeds MACHINE-01 & MACHINE-02
python tools/s02_cli.py reset --run-id "$S02_RUN_ID"

# Explicit F-02 raw-to-SQL replay and F-04 SQL read-outage toggle
python tools/s02_cli.py replay --project s02-clean --event-id s02-failure-02
python tools/s02_cli.py fault --fault sql_read_outage --enable --run-id "$S02_RUN_ID"
python tools/s02_cli.py fault --fault sql_read_outage --disable --run-id "$S02_RUN_ID"
```
