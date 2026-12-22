# TwinOps dashboard

The dashboard is a read-only operations console for the myCobot 280 Pi prototype. It turns telemetry into an anomaly score, maintenance risk, inspection action and explanatory evidence. It never sends motor commands.

## Navigation

| Route | Page | Purpose |
| --- | --- | --- |
| `/` | Overview | Fleet health, live signal path and robot register |
| `/twin` | Twin | One large selected-arm 3D pose plus condition snapshot and history |
| `/analysis` | Analysis | Ingest, normalize, anomaly, risk and maintenance action |
| `/explainability` | Explain AI | Prediction reasons, risk charts, formulas and feature evidence |
| `/operations` | Operations | Alert queue and maintenance ledger |
| `/simulation` | Simulation | Synthetic data controls, available from the footer |

Legacy routes redirect to the consolidated pages:

| Legacy route | Redirect |
| --- | --- |
| `/telemetry` | `/analysis` |
| `/predictive-maintenance` | `/analysis` |
| `/alerts` | `/operations` |
| `/maintenance` | `/operations` |

`<robot>` selection uses the `?robot=Robot-01` query parameter and is preserved by the redirects.

## Data sources

- The header badge shows `External data` when at least one robot is using the external provider; otherwise it shows `Mock data`.
- All displayed timestamps are UTC. The header includes a live UTC clock.
- Telemetry can come from the deterministic simulator or from the external ingest endpoint.
- With the real backend, `.env.real` sets `DT_TELEMETRY_PROVIDER=external` and `DT_SIM_ENABLED=false`.
- The backend marks external robots `Offline` after five minutes without fresh telemetry.

## Polling

| Data | Interval |
| --- | ---: |
| Header fleet badge | 15 s |
| Overview fleet | 5 s |
| Twin fleet roster | 5 s |
| Selected robot detail | 5 s |
| Telemetry charts | 10 s |
| Analysis health and assessments | 15 s |
| Analysis telemetry | 10 s |
| Explain AI assessments and health | 15 s |
| Operations alerts | 10 s |
| Operations maintenance history | 30 s |
| Operations robot scope | 30 s |
| Simulation status | 3 s |

The Twin 3D pose uses Server-Sent Events (SSE) when external telemetry is active; other panels use HTTP polling and can be refreshed manually where a refresh control is shown. SSE falls back to the latest stored sample if the stream is unavailable or stale.

## Overview

The overview is the fleet-level entry point:

- Six-stage pipeline: ingest, normalize, anomaly, risk, maintenance and explain.
- Fleet metrics: total robots, online count, robots needing attention, active alerts and average health.
- Robot register: compact cards with status, profile, health, anomaly, risk, alerts and last telemetry time.
- Explanatory cards define anomaly, risk and health without presenting them as failure probabilities.

Health is a composite score, not a synonym for risk category. A robot can therefore show a medium risk category and a low health score at the same time.

## Twin

The twin page is a single-arm focus view:

- The selected arm fills the page with a large `Home pose` / `Live pose` 3D model, using most of the available viewport height.
- With external telemetry, `Live pose` subscribes to `GET /api/stream/robots/{robot_id}` (SSE, `event: pose`). A badge shows `live`, `stale`, `polling fallback` or `disabled`. The stream is marked stale after 1.5 s without a pose.
- The URDF includes the Elephant Robotics Adaptive Gripper, mounted to the J6 flange and shown in a static open pose. Gripper state is display-only; the current telemetry contract exposes only J1–J6.
- **Composite cell (Robot-03):** when `platform === "composite"`, the arm has **no separate pedestal** — it is bolted directly onto the myAGV 2023 deck (manufacturer STL mesh) at **90° to the chassis axis** (`yawOffset = π/2`). The floor `BaseAccent` ring used by free-standing arms is not rendered. Optional AGV fields (`pose_*`, `battery_pct`, `nav_state`, `classification_*`) appear in a strip under the canvas when present on telemetry; the strip also shows a **Mount** tile (`No base · direct on AGV`).
- The condition snapshot shows the tool configuration (`adaptive_gripper` for Robot-01) and whether the baseline is `synthetic` or `field-calibrated`.
- The robot selector in the page header changes the `?robot=` query parameter and reloads only that one model.
- Scrolling below the 3D view exposes the condition snapshot, joint envelope, 15-minute angle history and recent telemetry buckets.
- No fleet cards or thumbnails are rendered, so only one WebGL scene and one URDF instance are active at a time.

The page polls the fleet roster every 5 seconds and the selected robot detail every 5 seconds. If WebGL is disabled or unavailable, the 3D area shows `[3D unavailable]`, while telemetry and condition snapshots stay visible.

The URDF preview is not a safety-certified digital twin and does not expose a control surface.

## Analysis

The analysis page is the full decision path for one robot:

1. `[01-02] Ingest & normalize` — joint history, latest sample, source, data quality, feature sample count and missing channels.
2. `[03] Anomaly prediction` — 24-hour anomaly/risk trend, threshold and largest ablation drivers.
3. `[04] Maintenance risk` — component table with observed value, baseline, severity, normalized weight and contribution.
4. `[05] Maintenance action` — recommended inspection list and assessment state.
5. `[06] Explainable AI` — a pointer to the dedicated Explain AI tab.

The anomaly model is an Isolation Forest (`isolation-forest-v3`) over six telemetry features. Data-gap rate is a risk component, not an anomaly-model input, because it describes acquisition quality rather than robot novelty. The risk score is a transparent weighted formula. Ablation explains model behavior, not physical causality. Missing signals are excluded from risk and renormalized rather than imputed with zero.

**Composite / myAGV analysis (Robot-03):** mobile-base signals are assessed *alongside* the arm model, never inside the Isolation Forest. AGV risk components: **AGV battery** (min window % vs a 25% comfort floor, softened while charging), **AGV lidar failures**, **AGV navigation faults** (error/stuck/blocked/…), and **AGV low classification confidence**. They appear in the risk component table, feature evidence and recommended inspection when AGV telemetry is present; arm-only robots omit them. Dedicated alerts: `agv_battery` (&lt;20%), `agv_lidar` (≥15%), `agv_nav` (≥20%).

`make eval-ai` produces a simulation-only, leave-one-robot-out benchmark with Isolation Forest, robust z-score and Mahalanobis baselines. The report includes PR-AUC, ROC-AUC, recall at a fixed FPR, false alarms per robot-day and detection delay. It is evidence about simulator behavior, not field validation.

## Explain AI

The Explain AI page turns one selected assessment into an audit trail:

- Prediction reasons: threshold margin, dominant anomaly ablation driver, dominant risk contributor, risk-band margin and missing-feature coverage.
- Charts: 24-hour risk/health trajectory with 30/60 risk bands, 24-hour anomaly trajectory with the decision threshold, contribution bars, and a risk-band gauge.
- Calculation detail: anomaly sigmoid calibration, anomaly frequency, severity caps, available-weight renormalization, weighted risk sum and the health penalty formula.
- Feature evidence: observed value, baseline, delta, anomaly ablation impact and risk points.
- Action and limitations: recommended inspection, data warnings, model notes and links to the operations ledger.

The page can select an earlier assessment from the latest 20 stored explanations. Missing evidence is excluded from risk and the remaining weights renormalize; the anomaly model imputes missing features only for its own score.

## Operations

The operations page combines two human workflows:

- Alert queue: newest alerts first, with severity, robot, status, message, relative time, acknowledge and resolve actions.
- Maintenance ledger: completed interventions with robot scope, event type, title, technician and notes.

Acknowledging or resolving an alert changes only the app database. Logging maintenance does not change telemetry or risk scores.

## Empty, loading and error states

- Offline robots can retain the last assessment while telemetry charts show `No samples in this time range`.
- Missing optional channels appear as `[-] channel` tags, not as zero-valued measurements.
- Empty queues and ledgers use explicit empty states instead of blank panels.
- API failures show an error panel with a retry action.
- The UI uses text labels and ASCII markers in addition to color.

## Design system

The dashboard follows `docs/DESIGN.md`:

- Berkeley Mono stack, falling back through IBM Plex Mono, JetBrains Mono and platform monospace fonts.
- Warm cream canvas, near-black ink, hairline borders.
- Flat surfaces with no shadows or gradients.
- 4px radius on interactive elements; sharp containers.
- One dark terminal-style hero card per primary page where used.
- Bracketed ASCII markers such as `[+]`, `[-]`, `[3D unavailable]` and `[open 3D twin]`.

## Limitations

- The bundled telemetry and assessments are synthetic unless the external provider is configured.
- The 3D model is a kinematic preview, not a physics simulation.
- The simulator motion envelope is not a verified hardware limit.
- The anomaly threshold is a relative decision boundary, not a failure probability.
- Risk is an inspection-prioritization score, not remaining useful life.
- Sparse external telemetry can make anomaly and risk scores look worse than the physical robot; inspect missing-channel warnings before acting.
