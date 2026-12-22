# TwinOps — myCobot 280 Pi Digital Twin

A runnable digital-twin prototype for a three-robot cell: two Elephant Robotics myCobot 280 Pi QA arms and one composite mobile manipulator (myCobot 280 Pi on a myAGV 2023 Pi base). It includes a React dashboard, a FastAPI service, deterministic mock telemetry, anomaly detection, predictive-maintenance risk prioritization, explainable AI, alerts, maintenance history and integration seams for a real telemetry owner.

> **Simulation disclaimer:** all bundled telemetry, assessments, alerts and maintenance examples are synthetic. Nothing here is a physical measurement, verified hardware limit, failure prediction or remaining-useful-life estimate. Do not command a physical robot from this prototype.

## What is implemented

- **Overview** — six-stage signal path, fleet metrics, compact robot register and live polling.
- **Robot twin** — one large 3D live/home pose for the selected arm (or the composite myCobot + procedural myAGV cell), including the Adaptive Gripper, with optional 10 Hz SSE pose streaming, condition snapshot, joint envelope, 15-minute history, AGV pose/battery/nav/classification strip, and telemetry buckets.
- **Analysis** — one page for ingest and normalization, anomaly prediction, weighted maintenance risk and recommended inspection.
- **Explain AI** — prediction reasons, 24-hour risk/anomaly charts, component contribution charts, exact formulas, feature evidence and limitations.
- **Operations** — alert queue with acknowledge/resolve actions and a maintenance ledger for human interventions.
- **Simulation** — footer utility for start/pause/reset, manual anomaly injection, scenario profiles and simulator metadata.
- **Backend** — seeded SQLite database, deterministic simulator, Isolation Forest novelty scoring, transparent risk score, alert lifecycle, external telemetry mapping and ingest endpoint, OpenAPI docs.
- **Ops** — Docker Compose stack, Make targets, dev script, tests and external data contract.

## Architecture

```text
React + Vite + Tailwind + Recharts + Three.js
                  │  relative /api, 3–30s polling
                  ▼
          FastAPI REST API (Uvicorn)
                  │
      ┌───────────┼────────────────┐
      ▼           ▼                ▼
 Mock provider  Analytics       Services
 deterministic  IsolationForest  assessments / alerts
 generator      risk + ablation  maintenance / seeding
      │           │                │
      └───────────┴────────► SQLite (SQLAlchemy)
```

- Dev: Vite on `:5173` proxies `/api` to FastAPI on `:8000`.
- Docker: nginx serves the SPA on `:8080` and proxies `/api` to the backend container.
- The Twin 3D pose uses Server-Sent Events (SSE) for external telemetry; other panels poll. Simulation runs in-process with a single guarded runner.

## Quick start with Docker

Requirements: Docker Desktop / Docker Engine with Compose v2.

```bash
docker compose up --build
```

- Frontend: <http://localhost:8080>
- API docs: <http://localhost:8000/docs>
- Health: <http://localhost:8000/api/health>

The first backend start seeds one day of simulated history (typically a few seconds, longer on slow machines). Data persists in the `twin-data` volume. Use **Simulation → Reset demo data** to wipe and reseed, or `docker compose down -v` to remove the volume.

Optional overrides: copy `.env.example` to `.env` and edit the `DT_*` values before starting. Compose reads host environment substitutions; most defaults already match local development.

## Quick start without Docker

### Backend (Python 3.11+)

```bash
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

If your Python 3.11 executable has another name, adjust the command. The bundled interpreter on the development machine is Python 3.11; Python 3.9 is not sufficient for the modern dependency set.

The default SQLite file is `backend/data/digital_twin.db`. Delete it while the backend is stopped to force a fresh seed on next start.

### Frontend (Node 20+)

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. The Vite dev server proxies `/api` to `http://localhost:8000` by default. Override with `VITE_PROXY_TARGET` if the backend port differs.

### Both at once

```bash
make dev
# or
./scripts/dev.sh
```

`make setup` creates the backend virtualenv and installs frontend dependencies.

## Using the app

1. Open **Overview**. Robot-01 is the healthy QA arm reference; Robot-02 demonstrates a temperature-drift fault profile; Robot-03 is the healthy composite mobile cell (arm + myAGV).
2. Open **Twin** for a large 3D view of the selected arm. Use the header selector to switch arms, then toggle `Home pose` and `Live pose`; the 3D model is a preview and never commands the arm.
3. Open **Analysis** for the operational path: ingest, normalize, anomaly, risk and maintenance action.
4. Open **Explain AI** for the prediction reasons, risk charts, formulas and evidence behind the selected assessment.
5. Open **Operations** to acknowledge or resolve alerts and log a maintenance intervention.
6. Use **Simulation** in the footer to pause/resume generation, inject a temporary anomaly, or reset all demo data.

All displayed timestamps are UTC. The UI uses text labels, not color alone, for statuses and risk.

## Simulated fleet profiles

| Robot | Profile | Platform | Simulated / demo behavior |
| --- | --- | --- | --- |
| Robot-01 | Healthy baseline (QA arm) | myCobot 280 Pi | Nominal operation with ordinary noise; healthy reference (external-ready). |
| Robot-02 | Temperature drift demo (QA arm) | myCobot 280 Pi | Simulated temperature rises progressively over the scenario timeline. |
| Robot-03 | Mobile manipulation cell | myCobot 280 Pi + myAGV 2023 | Healthy composite cell for transport and classification; AGV telemetry fields optional. |

The myAGV base is rendered as **procedural three.js geometry** (chassis, mecanum-style wheels, lidar puck, camera) — no external mesh file is required. An optional STEP→STL converter exists (`make assets-agv`) if you later want a manufacturer mesh.

The generator is deterministic for a given seed, robot and timestamp. Default cadence: 300s for older history, 60s for the last 24 hours, and 5s for the last 15 minutes. A 7-day seed creates a few thousand telemetry rows and hourly assessments over the latest 24 hours.

## Analytics approach

### Features

The latest 10-minute telemetry window is reduced to seven features:

1. Temperature deviation from baseline
2. Vibration deviation from baseline
3. Current-spike rate
4. Mean joint tracking error
5. Mean communication latency
6. Connection-failure rate
7. Estimated data-gap rate

The anomaly model uses the first six features. Temperature deviation is one-sided (`max(0, observed − baseline)`), so a cooler-than-baseline arm is not treated as degradation. Data-gap rate is excluded from the anomaly score because it describes acquisition quality rather than physical robot novelty; it remains a transparent risk component. Missing optional signals are marked unavailable, excluded from risk, and reported. They are not replaced with zero. The anomaly model imputes missing model features with training reference values and records a warning. In external mode, Robot-01 baselines are recalibrated from recent field temperature samples (robust median/MAD, last 500 samples, minimum 30) instead of the synthetic baseline.

### Anomaly score

`StandardScaler` + `IsolationForest` (220 trees, contamination 0.03), trained only on synthetic normal-operation windows (`isolation-forest-v3`, six telemetry features). The raw decision function is mapped to 0–100 with a documented sigmoid calibration (training median → 50, training 5th percentile → 85). **This is a relative novelty score, not a probability.** The default decision threshold is 62.

### Offline evaluation

`make eval-ai` runs a 24-hour simulation-only benchmark with 10-minute windows, leave-one-robot-out training and three detectors: Isolation Forest, a robust per-feature z-score and Mahalanobis distance. The fleet is the three configured robots (no mixed-profile exclusion). The report is written to `backend/data/anomaly_evaluation.json`.

Example run (2026-12-03T14:13:49Z, 432 windows: 106 positive / 326 negative), global metrics:

| Detector | PR-AUC | ROC-AUC | Recall @ 1% FPR | Precision @ threshold | False alarms / robot-day |
| --- | ---: | ---: | ---: | ---: | ---: |
| Isolation Forest | 0.696 | 0.941 | 0.028 | 0.750 | 0.44 |
| Robust z-score | 0.771 | 0.969 | 0.000 | 0.889 | 4.86 |
| Mahalanobis | 0.790 | 0.969 | 0.028 | 0.888 | 4.86 |

At the production threshold of 62 the detector recalls all positive windows but with about `11.9` false alarms per robot-day in this thin 3-robot benchmark. The result is deliberately not a victory claim for Isolation Forest: simple baselines often rank windows better in this synthetic benchmark. With only three robots the leave-one-robot-out fold is thin; threshold selection must still be driven by operator cost and field data. Threshold selection must be driven by operator cost and field data, not only by the training calibration. This benchmark cannot establish real failure-detection performance.

### Maintenance risk

The risk score is a transparent weighted sum of normalized component severities. Available weights are renormalized to 100%; unavailable components are excluded.

| Component | Default weight |
| --- | ---: |
| Anomaly frequency (24h) | 0.30 |
| Temperature deviation | 0.15 |
| Vibration deviation | 0.15 |
| Current-spike rate | 0.12 |
| Tracking-error deviation | 0.11 |
| Communication failures | 0.10 |
| Data-gap rate | 0.07 |

Risk categories: **Low** below 30, **Medium** from 30 to below 60, **High** at or above 60. Health is `clamp(100 − 0.45·risk − 0.35·anomaly − 8·gap − 6·max(0, commFailure−0.10), 0, 100)`. These are prioritization aids, **not certified predictive-maintenance or RUL outputs**.

### Explainability

- **Anomaly contributions** use model ablation: each feature is replaced by its training reference while others remain observed; the score change is reported as points and percentage.
- **Risk components** expose severity, normalized weight, observed value, baseline and contribution directly.
- **Narratives and recommendations** are deterministic rule-based text derived from those numbers.
- No SHAP dependency is required. Explanations describe model behavior, not proven physical causality.

## API

Interactive docs: <http://localhost:8000/docs> · OpenAPI JSON: <http://localhost:8000/openapi.json>

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Service/provider health |
| GET | `/api/robots` | Fleet snapshot |
| GET | `/api/robots/{robot_id}` | Robot detail, latest telemetry, baseline, envelopes |
| GET | `/api/robots/{robot_id}/telemetry?range=15m\|1h\|24h\|7d&signals=...` | Bucketed telemetry |
| GET | `/api/robots/{robot_id}/health?hours=24` | Current explanation + trend + active alerts |
| GET | `/api/robots/{robot_id}/explanations?limit=20` | Assessment explanations |
| GET | `/api/alerts?robot_id=&severity=&status=&limit=&offset=` | Alert log |
| POST | `/api/alerts/{alert_id}/acknowledge` | Acknowledge alert |
| POST | `/api/alerts/{alert_id}/resolve` | Resolve alert |
| GET | `/api/maintenance?robot_id=&limit=&offset=` | Maintenance history |
| POST | `/api/maintenance` | Create maintenance record |
| GET | `/api/simulation/status` | Simulator status, scenarios, manual events |
| POST | `/api/simulation/start\|pause\|reset` | Simulator actions (mock provider only) |
| POST | `/api/simulation/trigger-anomaly` | Temporary manual anomaly (mock provider only) |
| POST | `/api/integration/telemetry/ingest` | External full telemetry push (external provider only) |
| POST | `/api/integration/telemetry/pose` | High-rate live pose push for the 3D twin (external provider only) |
| POST | `/api/integration/baselines/recalibrate` | Recompute field baselines from stored external telemetry |
| GET | `/api/stream/robots/{robot_id}` | SSE pose stream (`event: pose`) for the Twin |

Errors use `{"error": {"code", "message", "details"}}`.

## Switching to real/external telemetry

The app ships with a mock provider. To connect another system:

```env
DT_TELEMETRY_PROVIDER=external
DT_EXTERNAL_TELEMETRY_URL=https://telemetry.example/robots
DT_EXTERNAL_API_KEY=...
DT_EXTERNAL_FIELD_MAP_JSON={"robot_id":"device.id","timestamp":"time","joints":"state.joints"}
DT_EXTERNAL_DEFAULT_TIMEZONE=UTC
DT_INGEST_TOKEN=choose-a-secret
```

Then either:

- **Push:** send normalized records to `POST /api/integration/telemetry/ingest` (with `X-Ingest-Token` when configured). For a smooth 3D twin, send joint-only poses to `POST /api/integration/telemetry/pose` at 10 Hz and full telemetry every 2 s.
- **Stream:** the Twin consumes `GET /api/stream/robots/{robot_id}` as SSE and falls back to the latest stored sample when the stream is stale or unavailable.
- **Pull:** run `cd backend && .venv/bin/python -m app.integrations.external_pull` from a scheduler. The example adapter performs one HTTP GET, validates, persists and refreshes assessments.

Simulation endpoints return 409 while `DT_TELEMETRY_PROVIDER=external`. In external mode no mock runner starts; the robot owner remains the source of truth. The full contract, units, mapping, duplicate/out-of-order rules and examples are in [`docs/data-contract.md`](docs/data-contract.md).

> The external adapter is an integration example, not a validated production connector. It assumes an HTTP JSON endpoint; adapters for MQTT, ROS 2, OPC UA or files should normalize to the same contract and call the same ingestion service.

## Configurationv

Copy `.env.example` to `.env`. All backend variables are prefixed `DT_`.

| Variable | Default | Notes |
| --- | --- | --- |
| `DT_TELEMETRY_PROVIDER` | `mock` | `mock` or `external` |
| `DT_DATABASE_URL` | `sqlite:///./data/digital_twin.db` | SQLAlchemy URL |
| `DT_SIM_ENABLED` | `true` | Start the in-process mock runner |
| `DT_SIM_INTERVAL_SECONDS` | `5` | Current-sample generation cadence |
| `DT_SIM_ASSESSMENT_INTERVAL_SECONDS` | `30` | Runner assessment cadence |
| `DT_DEMO_SEED` | `7` | Deterministic fleet/scenario seed |
| `DT_MODEL_SEED` | `42` | Isolation Forest training seed |
| `DT_ANOMALY_THRESHOLD` | `62` | Anomaly decision boundary |
| `DT_RISK_MEDIUM_THRESHOLD` | `30` | Medium-risk boundary |
| `DT_RISK_HIGH_THRESHOLD` | `60` | High-risk boundary |
| `DT_ALERT_COOLDOWN_MINUTES` | `60` | Dedupe/cooldown for recurring alerts |
| `DT_INGEST_TOKEN` | empty | Optional external-ingest shared secret |
| `DT_EXTERNAL_ASSESSMENT_INTERVAL_SECONDS` | `30` | Minimum spacing between full-telemetry assessments in external mode |
| `DT_CORS_ORIGINS` | localhost 5173/8080 | Comma-separated allowed origins |

History cadence and duration also have `DT_SIM_*` knobs in `.env.example`. Changing seeds or thresholds changes seeded results. Database schema is created with SQLAlchemy `create_all`; there is no migration framework.

## Tests

Backend (27 tests):

```bash
cd backend
.venv/bin/python -m pytest -q
```

Covers simulator determinism and degradation, risk behavior/missing signals, anomaly-model feature contract, evaluation metrics, API workflows, and external mapping plus end-to-end ingestion. Run the offline anomaly benchmark with:

```bash
make eval-ai
```

Frontend (10 Vitest + Testing Library tests):

```bash
cd frontend
npm test
npm run build
```

Covers formatting, telemetry chart transformations, overview/error states, alert actions/filtering and simulation reset/provider-disabled behavior.

## Project structure

```text
backend/
  app/
    analytics/       baselines, features, Isolation Forest, risk, XAI, offline evaluation
    api/routes/      health, robots, alerts, maintenance, simulation, integration
    core/            settings, errors, UTC helpers
    db/              SQLAlchemy models/session
    domain/          robot definitions and simulator constants
    integrations/    external pull example
    providers/       provider abstraction, mock, external, mapping
    services/        seeding, assessments, telemetry, alerts, maintenance, simulation
    simulator/       deterministic telemetry generator
    main.py          app factory/lifespan
  tests/             pytest suite
  data/              SQLite database (generated)
frontend/
  src/
    api/             typed REST client
    components/      layout, UI primitives, charts, 3D arm, cards
    hooks/           polling hook
    lib/             formatting and palette helpers
    pages/           five primary pages plus legacy redirects and simulation
    test/            Vitest suite and fixtures
docs/dashboard.md
docs/data-contract.md
docs/deploy-one-robot.md
docker-compose.yml
scripts/dev.sh
```

API types are mirrored in `frontend/src/types.ts` and are defined authoritatively in `backend/app/schemas/api.py`.

## Assumptions and limitations

- **Synthetic by default.** The three profiles, baselines, fault labels and maintenance records are generated or seeded examples. A read-only external path for one physical myCobot 280 Pi is implemented, but field validation is limited.
- **No robot control.** There is no motion command, ROS driver, authentication/authorization, safety interlock or PLC integration.
- **No failure labels.** The anomaly model is trained on normal synthetic behavior only; the offline benchmark is simulator-defined and does not validate real failure detection. Risk is not a failure probability or RUL.
- **Model calibration is heuristic.** Sigmoid mapping and the default threshold were tuned for demo separation, not calibrated on field data. The benchmark shows a large false-alarm/recall tradeoff around the default threshold.
- **SQLite and in-process simulation.** Suitable for a demo/single instance, not multi-worker or high-availability production. The runner is not coordinated across processes.
- **Streaming is limited.** Only the Twin pose uses SSE; all other panels poll. There is no WebSocket.
- **UTC everywhere.** Source systems must document time zones and clock synchronization.
- **Maintenance records do not feed the risk model.** They are history only.
- **Data contract scope.** Only Robot-01…Robot-03 are registered; validation and ingestion are examples, not a hardened data pipeline.
- **UI 3D is not CAD.** The arm is a simplified kinematic hierarchy for situational awareness.
- **No production security.** Optional shared ingest token only; put real deployments behind HTTPS, network policy, secret management and SSO.

## Troubleshooting

- **Backend exits on import or install:** confirm Python ≥ 3.11 (`python3 --version`) and use a clean venv.
- **Frontend shows “Could not load data”:** confirm the API is running at `:8000` and Vite is proxying, or open `/docs` directly. On Docker, wait for the backend healthcheck during first seed.
- **Empty or stale fleet:** delete `backend/data/digital_twin.db` while stopped (or reset demo data) and restart; a persistent DB deliberately keeps history.
- **Simulation controls disabled:** an external provider is selected. Set `DT_TELEMETRY_PROVIDER=mock` and restart.
- **Port conflicts:** set `BACKEND_PORT`/`FRONTEND_PORT` for `scripts/dev.sh`, or edit Compose ports. Change `VITE_PROXY_TARGET` if the backend port changes.
- **Charts empty for a range:** stop/resume the simulator or choose a wider range; the 15m window can be empty immediately after a reset while new samples accumulate.
- **Docker data reset:** `docker compose down -v` also removes the SQLite volume.
