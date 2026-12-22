# External telemetry data contract

This document defines the normalized payload accepted by TwinOps when a real telemetry owner replaces the mock simulator. The implementation is in `backend/app/providers/mapping.py`; the example adapters are in `backend/app/providers/external.py` and `backend/app/integrations/external_pull.py`.

> The default application is a simulator. A read-only external path for one physical myCobot 280 Pi (Robot-01) is implemented; it is still an integration seam, not a safety-certified production connector.

## 1. Transport options

Choose one integration path when the robot owner provides live data:

| Path | Description | Status |
| --- | --- | --- |
| HTTP push | `POST /api/integration/telemetry/ingest` with a JSON payload | Implemented |
| HTTP pose push | `POST /api/integration/telemetry/pose` for high-rate joint poses | Implemented |
| SSE stream | `GET /api/stream/robots/{robot_id}` emits `event: pose` | Implemented |
| HTTP pull | Set `DT_EXTERNAL_TELEMETRY_URL`; run `python -m app.integrations.external_pull` on a schedule | Example adapter implemented |
| MQTT / ROS 2 / files | Normalize in the robot team's adapter, then call the ingestion service or endpoint | Not implemented |

Set `DT_TELEMETRY_PROVIDER=external` before using either path. In this mode the mock simulator is disabled and simulation endpoints return HTTP 409.

## 2. Identifiers and payload shapes

Only the three seeded fleet identifiers are accepted:

`Robot-01` (QA arm), `Robot-02` (QA arm, temperature demo), `Robot-03` (composite myCobot + myAGV mobile cell).

If the real fleet uses different names, update the robot registry (`backend/app/domain/constants.py` and the seeded `robots` table) or map source identifiers to these IDs in the adapter. Unknown IDs are rejected per record.

Accepted top-level payloads:

```json
{ "records": [ { "...": "record" } ] }
```

```json
[ { "...": "record" } ]
```

```json
{ "robot_id": "Robot-01", "...": "single record fields" }
```

A JSON object without `records` and without a `robot_id` key is treated as an empty batch, not as a single record.

## 3. Normalized record fields

| Internal field | Required | Type | Unit | Notes |
| --- | --- | --- | --- | --- |
| `robot_id` | yes | string | — | One of the three IDs above. |
| `timestamp` | yes | ISO-8601 string, epoch seconds, or epoch milliseconds | UTC | Naive ISO timestamps use `DT_EXTERNAL_DEFAULT_TIMEZONE`. |
| `joints` | yes | array of exactly 6 finite numbers | degrees | `[J1..J6]` measured joint positions. |
| `velocities` | no | array of exactly 6 finite numbers or `null` | degrees/second | If present, all six values must be finite. |
| `tracking_error_deg` | no | finite number or `null` | degrees | Commanded/actual tracking difference. |
| `current_a` | no | finite number or `null` | amperes | Joint/motor current summary. |
| `temperature_c` | no | finite number or `null` | °C | Servo or representative joint temperature. |
| `vibration_mm_s` | no | finite number or `null` | mm/s | Representative vibration magnitude. |
| `latency_ms` | no | finite number or `null` | milliseconds | Telemetry round-trip / transport latency. |
| `connection_ok` | no | JSON boolean | — | Defaults to `true` when omitted. Use JSON `true`/`false`, not strings. |
| `mode` | no | string | — | e.g. `AUTO`, `MANUAL`, `IDLE`, `MAINTENANCE`, `UNKNOWN`. |
| `task` | no | string | — | e.g. `pick_and_place`, `palletizing`, `inspection`, `idle`, `unknown`. |
| `fault_label` | no | string or `null` | — | Optional source label. Shown as `latest_synthetic_label` in the UI. |
| `data_quality` | no | string | — | Defaults to `ok`. If the record is older than 120 seconds it is overwritten to `delayed`. |
| `component` | no | `arm` \| `agv` \| `both` | — | Defaults to `both`. Dual-Pi composite robots send separate `arm` and `agv` samples; the read path merges them. |

Missing optional metrics stay missing. The analytics layer excludes them from risk components, renormalizes available weights, and emits data warnings. It does not substitute zero.

Joint angles outside a physical datasheet range are still accepted by the data contract; the UI displays a simulator motion envelope that is explicitly not a verified hardware limit. Validate physical safety limits in the robot-side integration.

### Dual-agent (two Pis) for Robot-03

Robot-03 is a composite cell on **two Raspberry Pis**:

| Pi | Agent | `component` | Payload |
| --- | --- | --- | --- |
| Arm Pi | `scripts/pi_arm_agent.py` | `arm` | `joints` required + optional metrics; no AGV fields required |
| AGV Pi | `scripts/pi_agv_agent.py` | `agv` | AGV fields only; `joints` may be omitted (stored as zeros) |

Rules:

- Ingest dedup key is `(robot_id, timestamp, component)` — arm and AGV samples at the same second both store.
- `GET /api/robots/{id}` returns a **merged** latest sample: joints/metrics from the newest `arm`/`both` row, mobile-base fields from the newest `agv`/`both` row. `component` in the response is `"both"` after a merge.
- Assessments and joint charts **exclude** `component == "agv"` so placeholder joints never enter arm features or cadence estimates. AGV rows (and `both` rows) feed a **separate AGV feature set** used only for mobile-base risk/XAI/alerts (`agv_battery_pct`, `agv_lidar_failure_rate`, `agv_nav_fault_rate`, `agv_classification_low_conf_rate`).
- Only the arm agent should call `/api/integration/telemetry/pose` (10 Hz). The frontend merges SSE joints with polled `latest_telemetry` so the AGV strip keeps pose/battery/nav while the stream is live.

### Optional mobile-base (myAGV) fields

Robot-03 may include AGV state on ingest records (`component` `agv` or `both`). All are optional; arm-only records remain valid.

| Field | Type | Notes |
| --- | --- | --- |
| `pose_x_m` | float | Chassis x position (metres, odom/map frame). |
| `pose_y_m` | float | Chassis y position (metres). |
| `pose_yaw_rad` | float | Chassis yaw (radians). |
| `linear_speed_m_s` | float | Linear speed. |
| `angular_speed_rad_s` | float | Angular speed. |
| `battery_pct` | float 0–100 | Battery percentage. |
| `charging` | bool | Charging contact active. |
| `nav_state` | string | e.g. `idle`, `navigating`, `manual`, `charging`, `fault`. |
| `lidar_ok` | bool | Lidar/scan health flag. |
| `classification_label` | string | Latest classification result (transport/sort task). |
| `classification_confidence` | float 0–1 | Classifier confidence. |

These fields are stored on `telemetry_records` as nullable columns and surfaced on `LatestTelemetry` after the arm+AGV merge. Live pose SSE still carries joints only (plus any mapped AGV fields if present in the pose payload).

## 4. Timestamps

- Prefer RFC 3339 / ISO-8601 with an explicit offset, e.g. `"2026-10-29T18:04:05Z"`.
- Naive values such as `"2026-10-29T18:04:05"` are interpreted in `DT_EXTERNAL_DEFAULT_TIMEZONE` (IANA name, default `UTC`).
- Numeric values are treated as epoch seconds. Values greater than `10_000_000_000` are treated as epoch milliseconds.
- All values are normalized to UTC before storage and API output. The frontend labels timestamps as UTC.
- Records older than 120 seconds at ingestion time receive `data_quality="delayed"`.
- Do not mix robot clock and server clock assumptions without documenting the timezone. Clock skew affects anomaly windows.

## 5. Field mapping for source schemas

If the source payload does not already use these names, provide a JSON object in `DT_EXTERNAL_FIELD_MAP_JSON`. Keys are internal field names; values are dot-separated paths into each record. Unspecified fields keep their identity mapping.

Source payload:

```json
{
  "device": { "id": "Robot-03" },
  "time": "2026-10-29T18:04:05Z",
  "state": { "joints": [1, 2, 3, 4, 5, 6] },
  "thermal": { "c": 52.4 },
  "fault": null
}
```

Configuration:

```env
DT_EXTERNAL_FIELD_MAP_JSON={"robot_id":"device.id","timestamp":"time","joints":"state.joints","temperature_c":"thermal.c","fault_label":"fault"}
```

Paths that do not resolve evaluate to `null`. Missing required values cause that record to be rejected; missing optional values are accepted.

## 6. Batch processing semantics

The normalizer:

1. Rejects non-object records and records with unknown robot IDs, missing/invalid required fields, non-finite numbers, or malformed six-element vectors.
2. Counts out-of-order records and sorts accepted samples by `(timestamp, robot_id)`.
3. Collapses duplicates with the same `(robot_id, timestamp)`; **the last record in the submitted list wins**.
4. Marks samples older than 120 seconds as `data_quality="delayed"`.
5. Returns rejected records with their input index and reason. One bad record does not reject the whole batch unless the top-level payload itself is invalid.
6. Persists accepted records. Timestamps already present in the database are skipped as duplicates (`skipped_duplicates`).
7. Refreshes assessments for all robots when at least one record was accepted. In external mode this is throttled to at most once per `DT_EXTERNAL_ASSESSMENT_INTERVAL_SECONDS` (default 30 s).

The Twin consumes the SSE pose stream for live 3D motion; all other panels poll REST endpoints. There is no WebSocket.

## 7. Live pose stream

High-rate pose updates are deliberately separate from persisted telemetry. Pose records are kept in memory only; they do not write to SQLite, do not trigger assessments and do not create alerts.

`POST /api/integration/telemetry/pose` accepts the same `records` / list / single-record envelopes as full ingest, but only these fields are used:

| Field | Required | Notes |
| --- | --- | --- |
| `robot_id` | yes | One of the registered IDs. |
| `timestamp` | yes | ISO-8601 or epoch; newer poses replace older ones per robot. |
| `joints` | yes | Exactly six finite joint angles in degrees. |
| `connection_ok` | no | Defaults to `true`. |
| `mode` | no | Defaults to `UNKNOWN`. |
| `task` | no | Defaults to `unknown`. |

Example:

```bash
curl -X POST http://localhost:8000/api/integration/telemetry/pose \
  -H 'Content-Type: application/json' \
  -H 'X-Ingest-Token: replace-me' \
  -d '{
    "records": [
      {
        "robot_id": "Robot-01",
        "timestamp": "2026-11-26T10:00:00.100Z",
        "joints": [4.2, -12.1, -101.4, 3.8, -8.2, 0.4],
        "connection_ok": true,
        "mode": "AUTO",
        "task": "pick_and_place"
      }
    ]
  }'
```

Response:

```json
{
  "accepted": 1,
  "rejected": [],
  "robots_updated": ["Robot-01"]
}
```

The Twin subscribes to:

```text
GET /api/stream/robots/Robot-01
```

The stream sends `event: pose` frames plus periodic comment heartbeats:

```text
event: pose
data: {"robot_id":"Robot-01","timestamp":"2026-11-26T10:00:00.100Z","j1":4.2,...,"data_source":"external"}

: heartbeat
```

The frontend marks the stream stale after 1.5 s without a pose and falls back to `latest_telemetry`. Nginx must keep `proxy_buffering off` for `/api/stream/`.

## 8. Ingestion example

```bash
curl -X POST http://localhost:8000/api/integration/telemetry/ingest \
  -H 'Content-Type: application/json' \
  -H 'X-Ingest-Token: replace-me' \
  -d '{
    "records": [
      {
        "robot_id": "Robot-01",
        "timestamp": "2026-10-29T18:04:05Z",
        "joints": [4.2, -12.1, -101.4, 3.8, -8.2, 0.4],
        "velocities": [0.1, -0.4, 0.2, 0.0, 0.1, 0.0],
        "tracking_error_deg": 0.62,
        "current_a": 1.12,
        "temperature_c": 46.8,
        "vibration_mm_s": 0.71,
        "latency_ms": 28,
        "connection_ok": true,
        "mode": "AUTO",
        "task": "pick_and_place",
        "data_quality": "ok"
      }
    ]
  }'
```

Response:

```json
{
  "accepted": 1,
  "skipped_duplicates": 0,
  "rejected": [],
  "warnings": ["Assessments were refreshed for ingested telemetry."],
  "robots_updated": ["Robot-01"]
}
```

Authentication: set `DT_INGEST_TOKEN` and send it in `X-Ingest-Token`. If the token is unset, the endpoint has no authentication and should only be used on a trusted network. This is not production-grade identity, authorization, or key rotation.

Errors use the app-wide envelope:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed.",
    "details": []
  }
}
```

Important statuses:

- `409` — external ingestion called while the mock provider is active, or simulation action attempted while external provider is active.
- `401` — missing/invalid ingest token when one is configured.
- `422` — malformed payload or invalid query/body fields.
- `404` — unknown robot ID on read endpoints.

## 9. Rate, retention and quality expectations

- The simulator uses 5-second dense samples, 60-second recent history and 300-second coarse history. For the real Pi, the recommended split is 10 Hz pose pushes and full telemetry every 2 s. The assessment feature window is 10 minutes by default.
- The API aggregates telemetry into buckets for charts: 5s / 10s / 300s / 1800s for 15m / 1h / 24h / 7d under normal data volumes.
- Telemetry and assessments are retained indefinitely in SQLite by default. `DT_EXPOSURE_KEEP_DAYS` exists in settings but is not currently enforced by a cleanup job.
- A production integration should define sampling guarantees, clock synchronization, monotonic robot time, backfill policy, duplicate guarantees, and an explicit missing-data convention.
- The app stores a single representative value for each optional metric per timestamp. If the real robot emits per-joint temperatures/currents, the adapter must choose and document an aggregation (for example max joint temperature) before ingest.

## 10. What the robot team must provide

1. A stable identifier mapping for the three robots.
2. Joint positions in degrees for all six axes, plus optional velocities.
3. At least temperature, current, vibration, tracking error, latency and connection state for useful risk scoring. Missing signals degrade the explanation quality. The current Robot-01 integration has joint angles and temperature only; current, vibration, tracking error and latency remain missing.
4. Time synchronization and timezone documentation.
5. A transport (HTTP endpoint for pull, or a push adapter) with retry/backfill behavior.
6. Confirmed physical joint limits and safety rules; the app's envelopes are simulator-only.
7. Any real fault/maintenance labels available for validation. The current anomaly model is trained only on synthetic normal behavior and has not been validated against labeled failures.


## 11. Baseline metadata and recalibration

`GET /api/robots/{robot_id}` returns baseline values plus `configuration_id`, `tool_id`, `baseline_source`, `calibrated_at` and `calibration_samples`. Robot-01 uses `mycobot_280_pi_adaptive_gripper` / `adaptive_gripper`.

In external mode the backend recalibrates baselines from recent stored telemetry at startup. Only `data_source="external"` rows with non-null temperature are used; the default window is the latest 500 samples, with a minimum of 30. The median and MAD-derived spread replace the synthetic temperature baseline. Other signals keep their seeded references until enough field samples exist.

Manual recalibration:

```bash
curl -X POST http://localhost:8000/api/integration/baselines/recalibrate \
  -H 'X-Ingest-Token: replace-me'
```

After calibration or a model-version change, the backend re-scores the latest stored sample with the current model version and `create_alerts=false`, so the UI does not keep showing an obsolete score indefinitely.
