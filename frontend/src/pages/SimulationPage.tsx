import {
  Activity,
  AlertTriangle,
  Clock,
  Database,
  Pause,
  Play,
  RotateCcw,
  SlidersHorizontal,
  Timer,
  Zap,
} from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "@/api/client";
import {
  EmptyState,
  ErrorState,
  LoadingPanel,
  MetricCard,
  Notice,
  PageHeader,
  Panel,
  RiskBadge,
} from "@/components/ui";
import { usePolling } from "@/hooks/usePolling";
import {
  cn,
  formatInteger,
  formatNumber,
  formatRelative,
  formatUtc,
  riskTone,
} from "@/lib/format";
import type { SimulationStatus, TriggerAnomalyPayload } from "@/types";

function ManualAnomalyForm({
  status,
  onTriggered,
  disabled,
}: {
  status: SimulationStatus;
  onTriggered: (message: string) => void;
  disabled: boolean;
}) {
  const [robotId, setRobotId] = useState("Robot-02");
  const [scenario, setScenario] = useState(status.scenarios[0]?.key ?? "temperature");
  const [duration, setDuration] = useState("120");
  const [magnitude, setMagnitude] = useState("1.5");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    if (status.scenarios.length > 0 && !status.scenarios.some((item) => item.key === scenario)) {
      setScenario(status.scenarios[0].key);
    }
  }, [status.scenarios, scenario]);

  const selectedScenario = status.scenarios.find((item) => item.key === scenario);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const payload: TriggerAnomalyPayload = {
      robot_id: robotId,
      scenario,
      duration_seconds: Number(duration),
      magnitude: Number(magnitude),
    };
    if (!Number.isFinite(payload.duration_seconds) || (payload.duration_seconds ?? 0) < 10) {
      setError(new Error("Duration must be at least 10 seconds."));
      return;
    }
    if (!Number.isFinite(payload.magnitude) || (payload.magnitude ?? 0) <= 0) {
      setError(new Error("Magnitude must be greater than zero."));
      return;
    }
    setSubmitting(true);
    try {
      const result = await api.triggerAnomaly(payload);
      onTriggered(result.message);
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught : new Error("Could not trigger anomaly."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Panel
      title="Inject a manual anomaly"
      subtitle="Temporary scenario overlay applied to upcoming generated samples for one robot."
    >
      <form className="space-y-3.5" onSubmit={(event) => void submit(event)}>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="anomaly-robot" className="label">
              Robot
            </label>
            <select
              id="anomaly-robot"
              className="select"
              value={robotId}
              onChange={(event) => setRobotId(event.target.value)}
              disabled={disabled}
            >
              {Array.from({ length: 7 }, (_, index) => `Robot-0${index + 1}`).map((id) => (
                <option key={id} value={id}>
                  {id}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="anomaly-scenario" className="label">
              Scenario
            </label>
            <select
              id="anomaly-scenario"
              className="select"
              value={scenario}
              onChange={(event) => setScenario(event.target.value)}
              disabled={disabled}
            >
              {status.scenarios.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="anomaly-duration" className="label">
              Duration (seconds)
            </label>
            <input
              id="anomaly-duration"
              type="number"
              className="input"
              min={10}
              max={3600}
              step={10}
              value={duration}
              onChange={(event) => setDuration(event.target.value)}
              disabled={disabled}
              required
            />
          </div>
          <div>
            <label htmlFor="anomaly-magnitude" className="label">
              Magnitude
            </label>
            <input
              id="anomaly-magnitude"
              type="number"
              className="input"
              min={0.1}
              max={3}
              step={0.1}
              value={magnitude}
              onChange={(event) => setMagnitude(event.target.value)}
              disabled={disabled}
              required
            />
          </div>
        </div>

        {selectedScenario ? (
          <p className="rounded-lg border border-slate-800 bg-slate-950/40 px-3 py-2 text-[11px] leading-relaxed text-slate-400">
            {selectedScenario.description}
          </p>
        ) : null}

        {error ? <ErrorState error={error} compact /> : null}

        <button
          type="submit"
          className="btn btn-primary w-full"
          disabled={disabled || submitting || status.scenarios.length === 0}
        >
          <Zap className="h-4 w-4" aria-hidden="true" />
          {submitting ? "Injecting…" : "Trigger anomaly"}
        </button>
        <p className="text-[10px] leading-relaxed text-slate-600">
          Manual events are visible in the status table and affect only the synthetic signal
          generator. They do not modify robot firmware.
        </p>
      </form>
    </Panel>
  );
}

export default function SimulationPage() {
  const { data, error, loading, refreshing, refresh } = usePolling(
    () => api.simulationStatus(),
    3000,
  );
  const robots = usePolling(() => api.robots(), 30000);
  const [action, setAction] = useState<"start" | "pause" | "reset" | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const [actionError, setActionError] = useState<Error | null>(null);
  const [flash, setFlash] = useState<string | null>(null);

  const runAction = async (name: "start" | "pause" | "reset") => {
    setAction(name);
    setActionError(null);
    setFlash(null);
    try {
      const response =
        name === "start"
          ? await api.startSimulation()
          : name === "pause"
            ? await api.pauseSimulation()
            : await api.resetSimulation();
      setFlash(response.message);
      setConfirmReset(false);
      refresh();
    } catch (caught) {
      setActionError(caught instanceof Error ? caught : new Error("Simulation action failed."));
    } finally {
      setAction(null);
    }
  };

  const status = data;
  const available = status?.available ?? false;
  const running = status?.running ?? false;
  const paused = status?.paused ?? false;

  return (
    <div>
      <PageHeader
        eyebrow="Simulation controls"
        title="Mock fleet simulator"
        description="Control the synthetic telemetry generator, inject temporary behaviors and inspect simulated scenario coverage."
        actions={
          status ? (
            <span
              className={cn(
                "inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-[11px] font-medium",
                !available
                  ? "border-amber-400/30 bg-amber-400/10 text-amber-300"
                  : running && !paused
                    ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
                    : "border-slate-600/50 bg-slate-800/50 text-slate-300",
              )}
            >
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  !available
                    ? "bg-amber-400"
                    : running && !paused
                      ? "animate-pulse bg-emerald-400"
                      : "bg-slate-500",
                )}
              />
              {!available ? "Simulation disabled" : running && !paused ? "Running" : "Paused"}
            </span>
          ) : null
        }
      />

      {error && !data ? <ErrorState error={error} onRetry={refresh} /> : null}
      {error && data ? <ErrorState error={error} onRetry={refresh} compact /> : null}

      {loading && !data ? (
        <div className="panel p-5">
          <LoadingPanel rows={8} label="Loading simulation status" />
        </div>
      ) : null}

      {status ? (
        <div className="space-y-4">
          {!available ? (
            <Notice tone="warning" title="External provider selected" icon={AlertTriangle}>
              {status.message} Simulation controls are read-only while{" "}
              <span className="font-mono">DT_TELEMETRY_PROVIDER</span> is set to{" "}
              <span className="font-mono">{status.provider_kind}</span>. Switch the backend to the
              mock provider and restart to re-enable these controls.
            </Notice>
          ) : (
            <Notice tone="info" title="Synthetic environment" icon={SlidersHorizontal}>
              Telemetry is generated deterministically from seed{" "}
              <span className="font-mono">{status.seed}</span> every{" "}
              {status.interval_seconds}s. Manual anomalies are temporary overrides; reset wipes
              generated telemetry, assessments, alerts and maintenance records, then reseeds.
            </Notice>
          )}

          {actionError ? (
            <ErrorState error={actionError} onRetry={() => setActionError(null)} compact />
          ) : null}
          {flash ? (
            <Notice tone="success" title="Simulation updated">
              {flash}
            </Notice>
          ) : null}

          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            <MetricCard
              label="Provider"
              value={<span className="capitalize">{status.provider_kind}</span>}
              hint={status.provider}
              help="Telemetry provider currently active. Mock enables the simulator controls; external disables them."
              icon={SlidersHorizontal}
            />
            <MetricCard
              label="Seed"
              value={status.seed}
              hint={`Anchor ${formatUtc(status.anchor_at)}`}
              help="Deterministic seed used to generate repeatable synthetic fleet data."
              icon={Clock}
            />
            <MetricCard
              label="Tick interval"
              value={`${status.interval_seconds}s`}
              hint={`Last tick ${formatRelative(status.last_tick_at)}`}
              help="How often the mock generator creates a new telemetry sample."
              icon={Timer}
            />
            <MetricCard
              label="Telemetry rows"
              value={formatInteger(status.telemetry_rows)}
              hint="Stored synthetic records"
              help="Number of synthetic telemetry rows currently stored in the active database."
              icon={Database}
            />
            <MetricCard
              label="Last assessment"
              value={
                status.last_assessment_at
                  ? formatRelative(status.last_assessment_at)
                  : "Not yet"
              }
              hint={status.last_assessment_at ? formatUtc(status.last_assessment_at) : undefined}
              help="When the latest assessment was stored. A stalled value usually means the simulator is paused or disabled."
              icon={Activity}
            />
          </div>

          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="space-y-4">
              <Panel
                title="Simulator controls"
                subtitle={status.message}
                action={
                  refreshing ? (
                    <span className="text-[10px] text-cyan-300">Syncing…</span>
                  ) : (
                    <span className="text-[10px] text-slate-500">3s polling</span>
                  )
                }
              >
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => void runAction("start")}
                    disabled={!available || (running && !paused) || action !== null}
                  >
                    <Play className="h-4 w-4" aria-hidden="true" />
                    {action === "start" ? "Starting…" : paused ? "Resume" : "Start"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => void runAction("pause")}
                    disabled={!available || !running || paused || action !== null}
                  >
                    <Pause className="h-4 w-4" aria-hidden="true" />
                    {action === "pause" ? "Pausing…" : "Pause"}
                  </button>
                  {!confirmReset ? (
                    <button
                      type="button"
                      className="btn btn-danger ml-auto"
                      onClick={() => setConfirmReset(true)}
                      disabled={!available || action !== null}
                    >
                      <RotateCcw className="h-4 w-4" aria-hidden="true" />
                      Reset demo data
                    </button>
                  ) : (
                    <div className="ml-auto flex flex-wrap items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/5 px-2 py-1.5">
                      <span className="text-[11px] text-rose-200">
                        Erase generated data and reseed?
                      </span>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => void runAction("reset")}
                        disabled={action !== null}
                      >
                        {action === "reset" ? "Resetting…" : "Confirm reset"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => setConfirmReset(false)}
                        disabled={action !== null}
                      >
                        Cancel
                      </button>
                    </div>
                  )}
                </div>
                <div className="mt-4 grid gap-2 text-[10px] text-slate-500 sm:grid-cols-3">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/40 px-3 py-2">
                    <div className="uppercase tracking-[0.12em] text-slate-600">Anomaly threshold</div>
                    <div className="mt-0.5 font-mono text-xs text-slate-300">
                      {formatNumber(status.anomaly_threshold, 1)}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/40 px-3 py-2">
                    <div className="uppercase tracking-[0.12em] text-slate-600">Risk medium</div>
                    <div className="mt-0.5 font-mono text-xs text-slate-300">
                      {formatNumber(status.risk_medium_threshold, 1)}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/40 px-3 py-2">
                    <div className="uppercase tracking-[0.12em] text-slate-600">Risk high</div>
                    <div className="mt-0.5 font-mono text-xs text-rose-300">
                      {formatNumber(status.risk_high_threshold, 1)}
                    </div>
                  </div>
                </div>
              </Panel>

              <ManualAnomalyForm
                key={status.scenarios.map((item) => item.key).join(",")}
                status={status}
                disabled={!available}
                onTriggered={(message) => {
                  setFlash(message);
                  refresh();
                }}
              />
            </div>

            <div className="space-y-4">
              <Panel
                title="Manual anomaly events"
                subtitle="Temporary scenario overlays in the last reset window."
                contentClassName="p-0"
              >
                {status.manual_events.length === 0 ? (
                  <div className="p-4">
                    <EmptyState
                      title="No manual events"
                      message="Inject a temporary anomaly to see it listed here with its active window."
                      icon={Zap}
                    />
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="table-base min-w-[600px]">
                      <thead>
                        <tr>
                          <th scope="col">Robot</th>
                          <th scope="col">Scenario</th>
                          <th scope="col">Magnitude</th>
                          <th scope="col">Window (UTC)</th>
                          <th scope="col">State</th>
                        </tr>
                      </thead>
                      <tbody>
                        {status.manual_events.map((event, index) => (
                          <tr key={`${event.robot_id}-${event.started_at}-${index}`}>
                            <td className="font-mono text-xs text-slate-300">{event.robot_id}</td>
                            <td className="text-xs">
                              {event.label}
                              <div className="mt-0.5 font-mono text-[9px] text-slate-600">
                                {event.scenario}
                              </div>
                            </td>
                            <td className="font-mono text-xs tabular-nums">
                              {formatNumber(event.magnitude, 1)}×
                            </td>
                            <td className="whitespace-nowrap font-mono text-[10px] text-slate-400">
                              {formatUtc(event.started_at)}
                              <div className="text-slate-600">→ {formatUtc(event.expires_at)}</div>
                            </td>
                            <td>
                              <span
                                className={cn(
                                  "inline-flex rounded-full border px-2 py-0.5 text-[9px] font-semibold uppercase tracking-wide",
                                  event.active
                                    ? "border-amber-400/30 bg-amber-400/10 text-amber-300"
                                    : "border-slate-700 bg-slate-800/60 text-slate-500",
                                )}
                              >
                                {event.active ? "Active" : "Expired"}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Panel>

              <Panel
                title="Archetype profiles"
                subtitle="Deterministic scenarios seeded into the simulator. Profiles describe synthetic behavior only."
              >
                {robots.loading && !robots.data ? (
                  <LoadingPanel rows={5} label="Loading archetype profiles" />
                ) : (
                  <ul className="space-y-2">
                    {(robots.data?.items ?? []).map((robot) => {
                      const tone = riskTone(robot.risk_category);
                      return (
                        <li
                          key={robot.robot_id}
                          className="rounded-lg border border-slate-800 bg-slate-950/30 px-3 py-2.5"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="flex items-center gap-2">
                              <span className="font-mono text-[10px] text-slate-500">
                                {robot.robot_id}
                              </span>
                              <span className="text-xs font-medium text-slate-200">
                                {robot.profile}
                              </span>
                            </span>
                            <RiskBadge category={robot.risk_category} />
                          </div>
                          <p className="mt-1 text-[10px] leading-relaxed text-slate-500">
                            {robot.scenario_description}
                          </p>
                          <div className="mt-1 font-mono text-[9px] text-slate-600">
                            {robot.scenario_key}
                            {robot.latest_synthetic_label ? (
                              <span className={tone.text}> · active: {robot.latest_synthetic_label}</span>
                            ) : null}
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Panel>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
