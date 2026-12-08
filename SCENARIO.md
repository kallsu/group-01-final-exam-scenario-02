# S02 · Factory Management

A factory supervisor needs to spot a machine running hot, distinguish excessive vibration from a fault and stop the conveyor when a batch finishes. Build one simulated machine model for MACHINE-01 and MACHINE-02. Track maintenance and alert the supervisor when a link goes stale. The simulation uses fictional machine and maintenance IDs.

The [Lesson 11 baseline](README.md#start-the-stack) provides temperature, PM2.5, smoke and gas-leak telemetry and simulated manual air-conditioner and fan control. Its temperature fixture and automated smoke checks exercise the starter. Extend the simulator, device registry, gateway, ingestion, SQL, API and dashboard for Factory Management. The scope covers four sensor types and four actuator types: temperature and cooling fan, vibration and machine control, machine status and alarm, and production count and conveyor control.

Use the US and AC codes in issues and pull requests. Use the seven US IDs in the [group-answer record](template/group-answer.schema.yml). Cite the scenario case, requirement and fixture IDs from the [synthetic case matrix](fixtures/scenario-cases.yml). Record the run ID, expected and observed results and supporting broker, raw, SQL, browser and log evidence. Use fresh event IDs except where a case calls for deliberately reusing one.

## US-01 — Read current conditions from a phone

As a factory supervisor, I want to see the latest readings on my phone so that I can decide where to act first.

Trace `S02-C20` · `S02-R20` · `S02-X20`.

```gherkin
Scenario: AC-01 Trace one reading to a 390 px phone dashboard
  Given a clean SQL store and a temperature reading of 85 °C
  When I publish the fixture through the external MQTT broker and observe it on a separate subscriber
  Then one raw record and one processed SQL row match `s02-trace-01`
  And the browser at a 390 px viewport shows the same source event ID, value, unit and status.
```

## US-02 — Respond to heat and vibration

As a factory supervisor, I want to cool or slow a machine when its readings leave the normal range so that I can respond before the condition worsens.

Trace `S02-C01` · `S02-R01` · `S02-X01`.

```gherkin
Scenario: AC-02 Manual cooling
  Given MACHINE-01 reaches 85 °C, above 80 °C
  When I send a fan-start command over the network
  Then the fan reports on and the temperature falls to 82 °C. SQL and the browser show the original 85 °C with its event ID.
```

Trace `S02-C02` · `S02-R02` · `S02-X02`.

```gherkin
Scenario: AC-03 Manual speed reduction
  Given vibration reaches 12 mm/s, above 10 mm/s
  When I send the slow command
  Then the machine reports slow and speed drops from 100 to 60 rpm. SQL and the browser show the original 12 mm/s with its event ID.
```

Trace `S02-C05` · `S02-R05` · `S02-X05`.

```gherkin
Scenario: AC-04 Automatic cooling
  Given the machine is at 85 °C
  When the temperature rule runs
  Then the fan comes on and the temperature falls to 82 °C.
```

Trace `S02-C06` · `S02-R06` · `S02-X06`.

```gherkin
Scenario: AC-05 Automatic speed reduction
  Given vibration reaches 12 mm/s
  When the vibration rule runs
  Then the machine reports slow and drops from 100 to 60 rpm.
```

Check neighbouring values from a clean seed. At exactly 80 °C the heat rule stays idle. At exactly 10 mm/s the vibration rule stays idle. Record the original typed input separately from the reported actuator state and subsequent simulated effect.

## US-03 — Raise faults and finish a batch

As a factory supervisor, I want a visible fault warning and a conveyor that stops at the batch target so that I can supervise the line.

Trace `S02-C03` · `S02-R03` · `S02-X03`.

```gherkin
Scenario: AC-06 Manual fault alarm
  Given MACHINE-01 reports a fault
  When I send the alarm command
  Then the alarm reports on, the warning is visible and SQL and the browser show the fault for that event.
```

Trace `S02-C04` · `S02-R04` · `S02-X04`.

```gherkin
Scenario: AC-07 Manual conveyor stop
  Given the machine reaches 100 items
  When I send a stop command to the conveyor
  Then it reports stopped and throughput drops to 0 items/min. SQL and the browser show the count of 100 with its event ID.
```

Trace `S02-C07` · `S02-R07` · `S02-X07`.

```gherkin
Scenario: AC-08 Automatic fault alarm
  Given the machine reports a fault
  When the fault rule runs
  Then the alarm switches on and the warning is visible.
```

Trace `S02-C08` · `S02-R08` · `S02-X08`.

```gherkin
Scenario: AC-09 Automatic batch stop
  Given the count reaches the target of 100 items
  When the batch rule runs
  Then the conveyor reports stopped and throughput is 0 items/min.
```

The batch continues at 99 items. The alarm rule treats fault and normal reports distinctly. For the rule cases, compare raw, SQL, browser and reported state at the same source event ID where applicable.

## US-04 — Record maintenance when the link is stale

As a factory supervisor, I want to see that a machine has lost its connection and retain its maintenance record so that I can investigate without sending a command to an unresponsive machine.

Trace `S02-C09` · `S02-R09` · `S02-X09`.

```gherkin
Scenario: AC-10 Retain maintenance and deny stale-link control
  Given MACHINE-01 has a stale link and a maintenance entry M-01
  When I check the machine and attempt remote control
  Then M-01 is recorded, the stale alert appears and control is denied.
  And M-01 remains available after a later stale-link observation
```

## US-05 — Confirm the result of a remote command

As a factory supervisor, I want a state report from the device so that I can verify the effect of an accepted command.

Trace `S02-C22` · `S02-R22` · `S02-X22`.

```gherkin
Scenario: AC-11 Confirm authorised remote control and viewer denial
  Given an authorised operator and the simulated device in the fixture
  When I send the fan-start command for MACHINE-01 over MQTT
  Then the fan reports on and machine temperature falls to 82 °C
  And the separately published state report identifies the command it answers.
  And a viewer attempting the same action is denied before a command is published
  And the denied attempt produces no actuator effect
```

## US-06 — Trace a reading and verify recovery

As a system operator, I want to find where a reading failed so that I can explain what happened and check that service has recovered.

Trace `S02-C21` · `S02-R21` · `S02-X21`.

```gherkin
Scenario: AC-12 Reject malformed telemetry
  Given the fixture omits the required typed numeric field and supplies the string bad as its generic value
  When I publish the malformed fixture
  Then validation rejects it and neither raw storage nor SQL contains the event ID.
```

### F-01 · Duplicate delivery

Trace `S02-C23` · `S02-R23` · `S02-X23`.

```gherkin
Scenario: AC-13 Duplicate delivery
  Given an event ID absent from raw storage and SQL
  When I publish the same event twice
  Then there is one raw record and one SQL row. The duplicate is recorded and the effect occurs only once.
```

Inspect the independent subscriber, duplicate log and both event-ID queries. Clear this run, verify the ID is absent and rerun both deliveries.

### F-02 · SQL write failure and restoration

Trace `S02-C24` · `S02-R24` · `S02-X24`.

```gherkin
Scenario: AC-14 SQL write failure and restoration
  Given a clean run with the failed and follow-up IDs absent from storage
  When I force a SQL write failure for the first event
  Then the accepted raw record remains and its SQL row is absent
  When I restore writes and query the failed ID again
  Then it remains missed unless a documented retry or replay recovers it
  When I publish a fresh event with a different ID
  Then it produces one raw record and one SQL row
```

Capture the injected write error and raw-only state for the failed ID before restoring writes. Record the restore action and both IDs. If you support and invoke an explicit replay, record its exact command and result. During the reset, verify that writes are restored and both scoped IDs are absent before repeating the sequence.

### F-03 · Invalid numeric type

Trace `S02-C25` · `S02-R25` · `S02-X25`.

```gherkin
Scenario: AC-15 Invalid numeric type
  Given a clean run
  When I publish the invalid numeric field
  Then validation records the rejection reason and neither raw storage nor SQL contains the event ID.
```

Capture the subscriber input and rejection reason for the invalid temperature type. Query both stores by ID, reset the synthetic run and repeat the case.

### F-04 · SQL read outage

Trace `S02-C26` · `S02-R26` · `S02-X26`.

```gherkin
Scenario: AC-16 SQL read outage
  Given a stored reading
  When I interrupt SQL reads
  Then the API returns a safe HTTP 503 and the browser shows a retrieval error
  When I restore reads
  Then the same event is readable in the API and dashboard
```

Seed one readable event first. Capture the service status, safe API response and phone retrieval error during the outage. Restore reads and query the same event. Reset only the scoped data, seed and rerun.

Assign the four investigations to different workstreams. Link the issue or pull request and record the trigger, diagnosis, recovery and clean rerun in [debugging YAML](template/debugging.schema.yml). Use scoped reset and the documented seed.

## US-07 — Measure the time saved on a routine check

As a team lead, I want to compare the manual task with the prototype so that I can judge whether the change saves staff time.

Trace `S02-C30` · `S02-R30` · `S02-X30` · `S02-X31`.

```gherkin
Scenario: AC-17 Time the manual and prototype fault lookups
  Given MACHINE-01 reports a fault and MACHINE-02 is normal
  When the same operator performs the manual lookup and the prototype lookup under identical conditions
  Then both runs identify MACHINE-01 as the machine that needs an alarm and supervisor attention
  And the stopwatch runs from presentation to the correct answer for each trial
  And I record both times and the prototype-minus-baseline difference in seconds.
```

Use [cost-benefit YAML](template/cost-benefit.schema.yml) for S02-R30. Keep the public task fixture timings null until observed. Submit the two observed timings and their signed prototype-minus-baseline difference in seconds. Cite the group’s actual development hours and each cost input and label its basis. Cite a supplier quote for any paid hardware or hosting you deploy. Leave unsupported annual benefit, net benefit and payback as null and name the missing frequency and cost inputs.

## What to document and demonstrate

Trace a synthetic reading through the [assessed MQTT transport](README.md#factory-management-transport), validation, raw storage and processing into Docker-managed SQL. Compare the same source event in the dashboard at 390 px. Document an injection command or local HTTP POST accepting a case and JSON fixture while preserving event and device IDs. Give read-only raw and processed lookup queries, a browser page and data endpoint, command and state payloads, timeouts and a scoped reset.

Enforce role permissions on the server and deny remote control when the link is stale. Use synthetic IDs and avoid collecting worker identities. Explain what you collect, who has access, retention, deletion and PDPA rights in the [group-answer record](template/group-answer.schema.yml). Describe the simulated scope of the controls. Keep credentials out of files, MQTT payloads and logs, and return safe errors. Follow the [student guide](STUDENT-GUIDE.md) for submission and the [AI evidence guide](AI-EVIDENCE.md) for attribution and verification.

## Six workstreams

Link each member’s substantive issues, pull requests, commits, reviews and reruns. Each member explains their own work in the individual viva.

| Workstream | Handoff | Verification |
| --- | --- | --- |
| W1 · Device and gateway | Publish typed telemetry and accept scoped commands | S02-C01, S02-C23 (F-01 lead) |
| W2 · Ingestion and raw storage | Broker event ID into accepted raw row | S02-C02, S02-C24 (F-02 lead) |
| W3 · Processing and SQL | Raw event ID into typed SQL row | S02-C03, S02-C25 (F-03 lead) |
| W4 · Dashboard and control | SQL result to browser and network command to reported effect | S02-C04, S02-C26 (F-04 lead) |
| W5 · Failure and recovery | Orchestrate service boundaries and reset | S02-C20, S02-C30 |
| W6 · Reproducibility and cost | Two clean runs, comparison and ZIP | S02-C20, S02-C30 |

## Test cases and fixtures

The [fixture matrix](fixtures/scenario-cases.yml) gives the supplied trace, typed payloads and expected outcomes. Record actual results separately from these synthetic inputs.

| Case | Requirement | Fixture |
| --- | --- | --- |
| S02-C01 | S02-R01 | S02-X01 |
| S02-C02 | S02-R02 | S02-X02 |
| S02-C03 | S02-R03 | S02-X03 |
| S02-C04 | S02-R04 | S02-X04 |
| S02-C05 | S02-R05 | S02-X05 |
| S02-C06 | S02-R06 | S02-X06 |
| S02-C07 | S02-R07 | S02-X07 |
| S02-C08 | S02-R08 | S02-X08 |
| S02-C09 | S02-R09 | S02-X09 |
| S02-C20 | S02-R20 | S02-X20 |
| S02-C21 | S02-R21 | S02-X21 |
| S02-C22 | S02-R22 | S02-X22 |
| S02-C23 | S02-R23 | S02-X23 |
| S02-C24 | S02-R24 | S02-X24 |
| S02-C25 | S02-R25 | S02-X25 |
| S02-C26 | S02-R26 | S02-X26 |
| S02-C30 | S02-R30 | S02-X30, S02-X31 |
