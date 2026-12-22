import {
  AlertTriangle,
  ArrowUpRight,
  Bell,
  ClipboardCheck,
  Gauge,
  HeartPulse,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import RobotSelector from "@/components/RobotSelector";
import SeriesChart, { type ChartDatum, type ChartSeries } from "@/components/SeriesChart";
import {
  EmptyState,
  ErrorState,
  LoadingPanel,
  MetricCard,
  Notice,
  PageHeader,
  Panel,
  ProgressBar,
  RiskBadge,
} from "@/components/ui";
import { usePolling } from "@/hooks/usePolling";
import {
  cn,
  formatNumber,
  formatUtc,
  healthTone,
  riskTone,
} from "@/lib/format";
import { ACCENT } from "@/lib/palette";
import type { RobotHealthResponse } from "@/types";

const TREND_SERIES: ChartSeries[] = [
  { key: "anomaly_score", label: "Anomaly score", color: ACCENT.cyan },
  { key: "maintenance_risk_score", label: "Maintenance risk", color: ACCENT.amber },
];

function trendData(health: RobotHealthResponse): ChartDatum[] {
  return health.trend.map((point) => ({
    time: Date.parse(point.timestamp),
    anomaly_score: point.anomaly_score,
    maintenance_risk_score: point.maintenance_risk_score,
  }));
}

function RiskContent({ robotId }: { robotId: string }) {
  const health = usePolling(() => api.health(robotId, 24), 15000);
  const data = health.data;
  const current = data?.current ?? null;
  const trend = data ? trendData(data) : [];
  const threshold = current?.anomaly_threshold ?? 62;
  const tone = current ? riskTone(current.risk_category) : riskTone("Unknown");

  const anomalyDrivers =
    current?.anomaly_contributions
      .filter(
        (item) =>
          item.available &&
          item.contribution_pct !== null &&
          item.score_impact !== null &&
          item.score_impact > 0,
      )
      .sort((a, b) => (b.contribution_pct ?? 0) - (a.contribution_pct ?? 0))
      .slice(0, 5) ?? [];

  const abnormalEvents =
    data?.trend
      .filter(
        (point) =>
          point.anomaly_score >= threshold ||
          point.risk_category === "High" ||
          point.risk_category === "Medium",
      )
      .slice(-6)
      .reverse() ?? [];

  if (health.loading && !data) {
    return (
      <div className="panel p-5">
        <LoadingPanel rows={8} label="Loading maintenance risk" />
      </div>
    );
  }

  if (health.error && !data) {
    return <ErrorState error={health.error} onRetry={health.refresh} />;
  }

  if (!data) return null;

  return (
    <div className="space-y-4">
      {health.error ? <ErrorState error={health.error} onRetry={health.refresh} compact /> : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard
          label="Anomaly score"
          value={current ? formatNumber(current.anomaly_score, 1) : "—"}
          hint={current ? `Threshold ${formatNumber(current.anomaly_threshold, 1)}` : "No assessment"}
          help="0–100 novelty score comparing the latest telemetry window with learned normal behavior. The threshold is the decision boundary; this is not a failure probability."
          icon={Gauge}
          tone={
            current && current.anomaly_score >= current.anomaly_threshold
              ? "text-rose-300"
              : "text-slate-100"
          }
        />
        <MetricCard
          label="Maintenance risk"
          value={current ? formatNumber(current.maintenance_risk_score, 1) : "—"}
          hint={<RiskBadge category={current?.risk_category ?? "Unknown"} />}
          help="Weighted 0–100 prioritization score combining anomaly frequency, thermal, vibration, electrical, tracking, communication and data-coverage evidence."
          icon={ShieldAlert}
          tone={tone.text}
        />
        <MetricCard
          label="Health score"
          value={current ? formatNumber(current.health_score, 0) : "—"}
          hint="0–100 composite health"
          help="0–100 composite score derived from maintenance risk, anomaly score, communication and data coverage. Higher is healthier."
          icon={HeartPulse}
          tone={current ? healthTone(current.health_score).text : "text-slate-100"}
        />
        <MetricCard
          label="Active alerts"
          value={data.active_alerts}
          hint={
            <Link to={`/alerts?robot=${encodeURIComponent(robotId)}`} className="link">
              View alert details
            </Link>
          }
          help="Unresolved alerts for this robot. Open and acknowledged alerts both count."
          icon={Bell}
          tone={data.active_alerts > 0 ? "text-rose-300" : "text-slate-100"}
        />
        <MetricCard
          label="Assessment window"
          value={current ? `${current.sample_count}` : "—"}
          hint={current ? `${current.sample_count} samples · feature window` : "Awaiting assessment"}
          help="Number of telemetry samples used by the latest assessment window."
          icon={Sparkles}
        />
      </div>

      <Notice tone="warning" title="How to read this page">
        The anomaly score answers “is this behavior unusual?”. Maintenance risk answers “which
        robot should be inspected first?”. Neither is a failure probability or remaining useful
        life estimate. Use them to prioritize human inspection, not to schedule an automatic stop.
      </Notice>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(300px,1fr)]">
        <Panel
          title="Risk and anomaly trend"
          subtitle={`${data.assessment_interval_note} · ${data.trend.length} assessment points`}
          action={
            <span className="flex items-center gap-2 text-[10px] text-slate-500">
              <span className="h-1.5 w-1.5 rounded-full bg-cyan-400" />
              24 h UTC
            </span>
          }
        >
          <SeriesChart
            data={trend}
            series={TREND_SERIES}
            unit="score"
            height={300}
            referenceLines={[
              { y: threshold, label: `Anomaly threshold ${formatNumber(threshold, 0)}`, color: ACCENT.cyan },
              {
                y: 60,
                label: "High risk 60",
                color: ACCENT.rose,
                labelPosition: "insideTopLeft",
              },
            ]}
          />
          <p className="mt-2 text-[10px] leading-relaxed text-slate-500">
            Trend points are stored assessments (hourly seeded history, then the live assessment
            cadence). The dashed line is the anomaly decision boundary; maintenance risk has its
            own 30 / 60 category boundaries. “High risk” here is the tuned prioritization
            threshold, not a failure likelihood.
          </p>
        </Panel>

        <div className="space-y-4">
          <Panel
            title="Suggested inspection"
            subtitle={
              current?.onset_text ??
              "No assessment available; recommendations will appear after the first evaluation."
            }
            action={
              <Link
                to={`/explainability?robot=${encodeURIComponent(robotId)}`}
                className="inline-flex items-center gap-0.5 text-[11px] font-medium text-cyan-300 hover:text-cyan-200"
              >
                Explain
                <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
              </Link>
            }
          >
            {current ? (
              <ol className="space-y-2.5">
                {current.recommended_inspection.map((item, index) => (
                  <li key={`${index}-${item}`} className="flex gap-2.5 text-xs leading-relaxed text-slate-300">
                    <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded bg-cyan-400/10 font-mono text-[9px] text-cyan-300">
                      {index + 1}
                    </span>
                    {item}
                  </li>
                ))}
              </ol>
            ) : (
              <EmptyState
                title="No assessment yet"
                message="Start or resume the simulator, then wait for the next assessment cycle."
                icon={ClipboardCheck}
              />
            )}
            {current?.data_warnings.length ? (
              <div className="mt-4">
                <Notice tone="warning" title="Data warnings">
                  <ul className="list-disc space-y-1 pl-4">
                    {current.data_warnings.map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                  </ul>
                </Notice>
              </div>
            ) : null}
          </Panel>

          <Panel title="Assessment snapshot" subtitle={current ? formatUtc(current.assessment_timestamp) : "—"}>
            {current ? (
              <dl className="space-y-2 text-xs">
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Detected</dt>
                  <dd className="text-right text-slate-300">{current.detected}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Onset</dt>
                  <dd className="text-right text-slate-300">{current.onset_text}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Anomaly frequency</dt>
                  <dd className="font-mono tabular-nums text-slate-300">
                    {formatNumber(current.anomaly_frequency * 100, 0)}%
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Model</dt>
                  <dd className="text-right font-mono text-[10px] text-slate-400">
                    isolation-forest-v3
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="text-xs text-slate-500">No current assessment.</p>
            )}
          </Panel>
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Panel
          title="Risk components"
          subtitle="Each component is normalized against the learned baseline and weighted into the maintenance risk score. Missing signals are excluded and remaining weights are renormalized."
          contentClassName="p-0"
        >
          {current ? (
            <div className="overflow-x-auto">
              <table className="table-base">
                <thead>
                  <tr>
                    <th scope="col">Component</th>
                    <th scope="col">Observed</th>
                    <th scope="col">Baseline</th>
                    <th scope="col">Severity</th>
                    <th scope="col">Weight</th>
                    <th scope="col">Contribution</th>
                  </tr>
                </thead>
                <tbody>
                  {current.risk_components.map((component) => (
                    <tr key={component.key} className={component.available ? "" : "opacity-50"}>
                      <th scope="row" className="text-left font-medium text-slate-300">
                        <div>{component.label}</div>
                        {component.note ? (
                          <div className="mt-0.5 max-w-xs text-[10px] font-normal text-slate-500">
                            {component.note}
                          </div>
                        ) : null}
                      </th>
                      <td className="whitespace-nowrap font-mono text-xs tabular-nums">
                        {component.observed === null
                          ? "—"
                          : `${formatNumber(component.observed, 2)} ${component.unit}`}
                      </td>
                      <td className="whitespace-nowrap font-mono text-xs tabular-nums text-slate-500">
                        {component.reference === null
                          ? "—"
                          : `${formatNumber(component.reference, 2)} ${component.unit}`}
                      </td>
                      <td className="min-w-28">
                        <div className="flex items-center gap-2">
                          <ProgressBar
                            value={component.severity_pct}
                            barClassName={
                              (component.severity_pct ?? 0) >= 67
                                ? "bg-rose-400"
                                : (component.severity_pct ?? 0) >= 34
                                  ? "bg-amber-400"
                                  : "bg-emerald-400"
                            }
                            label={`${component.label} severity`}
                          />
                          <span className="w-8 text-right font-mono text-[10px] text-slate-500">
                            {component.severity_pct === null
                              ? "—"
                              : `${formatNumber(component.severity_pct, 0)}%`}
                          </span>
                        </div>
                      </td>
                      <td className="font-mono text-xs tabular-nums text-slate-400">
                        {component.weight_pct === null
                          ? "—"
                          : `${formatNumber(component.weight_pct, 0)}%`}
                      </td>
                      <td className="font-mono text-xs tabular-nums text-slate-300">
                        {component.contribution === null
                          ? "—"
                          : formatNumber(component.contribution, 2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="p-4">
              <EmptyState
                title="No risk components"
                message="An assessment is required before components can be shown."
              />
            </div>
          )}
        </Panel>

        <Panel
          title="Largest anomaly drivers"
          subtitle="Model-ablation contribution to the anomaly score. This is an explanation, not causal proof."
        >
          {anomalyDrivers.length > 0 ? (
            <div className="space-y-3">
              {anomalyDrivers.map((driver) => (
                <div key={driver.key}>
                  <div className="mb-1 flex items-baseline justify-between gap-2">
                    <span className="text-xs text-slate-300">{driver.label}</span>
                    <span className="font-mono text-[10px] text-slate-500">
                      +{formatNumber(driver.score_impact, 1)} pts ·{" "}
                      {formatNumber(driver.contribution_pct, 0)}%
                    </span>
                  </div>
                  <ProgressBar
                    value={driver.contribution_pct}
                    barClassName="bg-cyan-400"
                    label={`${driver.label} anomaly contribution`}
                  />
                </div>
              ))}
              <p className="pt-1 text-[10px] leading-relaxed text-slate-500">
                Contributions sum to roughly the model score change. Features with zero impact
                are omitted here but remain visible in the full explanation.
              </p>
            </div>
          ) : (
            <EmptyState
              title="No positive anomaly drivers"
              message="The latest window is not unusual, or all feature impacts are zero."
              icon={Gauge}
            />
          )}
        </Panel>
      </div>

      <Panel
        title="Recent abnormal assessments"
        subtitle={`Last 6 trend points at or above the current anomaly/risk attention boundaries`}
        contentClassName="p-0"
      >
        {abnormalEvents.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th scope="col">Assessment (UTC)</th>
                  <th scope="col">Anomaly</th>
                  <th scope="col">Risk</th>
                  <th scope="col">Category</th>
                  <th scope="col">Health</th>
                </tr>
              </thead>
              <tbody>
                {abnormalEvents.map((event) => {
                  const eventTone = riskTone(event.risk_category);
                  return (
                    <tr key={event.timestamp}>
                      <td className="whitespace-nowrap font-mono text-[11px] text-slate-400">
                        {formatUtc(event.timestamp)}
                      </td>
                      <td
                        className={cn(
                          "font-mono tabular-nums",
                          event.anomaly_score >= threshold ? "text-rose-300" : "text-slate-300",
                        )}
                      >
                        {formatNumber(event.anomaly_score, 1)}
                      </td>
                      <td className="font-mono tabular-nums">
                        {formatNumber(event.maintenance_risk_score, 1)}
                      </td>
                      <td>
                        <span className={cn("inline-flex items-center gap-1.5 text-xs", eventTone.text)}>
                          <span className={cn("h-1.5 w-1.5 rounded-full", eventTone.dot)} />
                          {event.risk_category}
                        </span>
                      </td>
                      <td className="font-mono tabular-nums">
                        {formatNumber(event.health_score, 0)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-4">
            <EmptyState
              title="No abnormal assessments in the last 24 hours"
              message="The robot has stayed below both the anomaly and risk attention boundaries."
              icon={AlertTriangle}
            />
          </div>
        )}
      </Panel>

      {current ? (
        <Panel title="Model limitations">
          <ul className="grid gap-2 text-[11px] leading-relaxed text-slate-400 sm:grid-cols-2">
            {current.model_notes.map((note) => (
              <li key={note} className="flex gap-2">
                <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-600" />
                {note}
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}
    </div>
  );
}

export default function PredictiveMaintenancePage() {
  const [params, setParams] = useSearchParams();
  const robots = usePolling(() => api.robots(), 15000);
  const requested = params.get("robot") ?? "Robot-01";
  const [selected, setSelected] = useState(requested);
  const robotExists = robots.data?.items.some((robot) => robot.robot_id === selected);

  useEffect(() => {
    if (robots.data && !robotExists) {
      const fallback = robots.data.items[0]?.robot_id ?? "Robot-01";
      setSelected(fallback);
      setParams({ robot: fallback }, { replace: true });
    }
  }, [robots.data, robotExists, setParams]);

  const onChange = (robotId: string) => {
    setSelected(robotId);
    setParams({ robot: robotId }, { replace: true });
  };

  return (
    <div>
      <PageHeader
        eyebrow="Predictive maintenance"
        title="Risk prioritization and inspection guidance"
        description="A transparent weighted risk score combines anomaly frequency, thermal, vibration, electrical, tracking, communication and data-coverage evidence."
        actions={
          <RobotSelector
            robots={robots.data?.items ?? null}
            value={selected}
            onChange={onChange}
            id="risk-robot"
          />
        }
      />

      {robots.error && !robots.data ? (
        <ErrorState error={robots.error} onRetry={robots.refresh} />
      ) : null}

      <RiskContent key={selected} robotId={selected} />
    </div>
  );
}
