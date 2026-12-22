import { AlertTriangle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import Pipeline, { type PipelineTone } from "@/components/Pipeline";
import RobotSelector from "@/components/RobotSelector";
import SeriesChart, { telemetryChartData, type ChartSeries } from "@/components/SeriesChart";
import {
  EmptyState,
  ErrorState,
  LoadingPanel,
  Notice,
  PageHeader,
  Panel,
  ProgressBar,
  RiskBadge,
  SectionHeading,
  StatusBadge,
} from "@/components/ui";
import { usePolling } from "@/hooks/usePolling";
import {
  cn,
  formatNumber,
  formatRelative,
  formatSignalValue,
  formatUtc,
  healthTone,
  riskTone,
} from "@/lib/format";
import { ACCENT, JOINT_COLORS } from "@/lib/palette";
import type { LatestTelemetry, RiskCategory } from "@/types";

const JOINT_SERIES: ChartSeries[] = JOINT_COLORS.map((color, index) => ({
  key: `j${index + 1}`,
  label: `J${index + 1}`,
  color,
}));

const SCORE_SERIES: ChartSeries[] = [
  { key: "anomaly_score", label: "Anomaly", color: ACCENT.cyan },
  { key: "maintenance_risk_score", label: "Risk", color: ACCENT.amber },
];

const SIGNALS: Array<{ key: keyof LatestTelemetry; label: string }> = [
  { key: "temperature_c", label: "temperature" },
  { key: "current_a", label: "current" },
  { key: "vibration_mm_s", label: "vibration" },
  { key: "tracking_error_deg", label: "tracking" },
  { key: "latency_ms", label: "latency" },
];

function riskToneFor(category: RiskCategory | undefined): PipelineTone {
  if (category === "High") return "bad";
  if (category === "Medium") return "warn";
  if (category === "Low") return "good";
  return "neutral";
}

function ScoreStat({
  label,
  value,
  detail,
  tone,
}: {
  label: string;
  value: string;
  detail: string;
  tone?: string;
}) {
  return (
    <div className="border-b border-r border-slate-700 p-3">
      <div className="mono-label">{label}</div>
      <div className={cn("mt-1 text-[24px] font-bold leading-none tabular-nums", tone ?? "text-slate-100")}>
        {value}
      </div>
      <div className="mt-1 text-[9px] text-slate-500">{detail}</div>
    </div>
  );
}

function AnalysisContent({ robotId }: { robotId: string }) {
  const detail = usePolling(() => api.robot(robotId), 5000);
  const health = usePolling(() => api.health(robotId, 24), 15000);
  const telemetry = usePolling(() => api.telemetry(robotId, "1h"), 10000);
  const robot = detail.data;
  const current = health.data?.current ?? null;
  const threshold = current?.anomaly_threshold ?? robot?.anomaly_threshold ?? null;
  const detected =
    current !== null && threshold !== null && current.anomaly_score >= threshold;

  const missing = useMemo(
    () => SIGNALS.filter((signal) => robot?.latest_telemetry?.[signal.key] == null),
    [robot],
  );
  const topDriver = current?.anomaly_contributions
    .filter((item) => item.available && (item.contribution_pct ?? 0) > 0)
    .sort((a, b) => (b.contribution_pct ?? 0) - (a.contribution_pct ?? 0))[0];

  const stages = [
    {
      id: "ingest",
      label: "Ingest",
      value: robot?.last_telemetry_at ? formatRelative(robot.last_telemetry_at) : "—",
      detail: robot?.latest_telemetry?.data_quality ?? "no sample",
      tone: robot?.status === "Offline" ? ("warn" as const) : ("good" as const),
    },
    {
      id: "normalize",
      label: "Normalize",
      value: current ? `${current.sample_count}` : "—",
      detail: `${missing.length} missing signals`,
      tone: missing.length > 0 ? ("warn" as const) : ("good" as const),
    },
    {
      id: "anomaly",
      label: "Anomaly",
      value: current ? formatNumber(current.anomaly_score, 1) : "—",
      detail: threshold !== null ? `threshold ${formatNumber(threshold, 0)}` : "no threshold",
      tone: detected ? ("bad" as const) : ("good" as const),
    },
    {
      id: "risk",
      label: "Risk",
      value: current ? formatNumber(current.maintenance_risk_score, 1) : "—",
      detail: current?.risk_category ?? "no assessment",
      tone: riskToneFor(current?.risk_category),
    },
    {
      id: "maintenance",
      label: "Maintenance",
      value: current ? `${current.recommended_inspection.length}` : "—",
      detail: `${health.data?.active_alerts ?? 0} active alerts`,
      tone: (health.data?.active_alerts ?? 0) > 0 ? ("warn" as const) : ("good" as const),
    },
    {
      id: "explain",
      label: "Explain AI",
      value: topDriver?.label ?? "—",
      detail: "model ablation",
      tone: "accent" as const,
    },
  ];

  if (health.loading && !health.data) {
    return (
      <div className="panel p-4">
        <LoadingPanel rows={8} label="Loading analysis" />
      </div>
    );
  }

  if (health.error && !health.data) {
    return <ErrorState error={health.error} onRetry={health.refresh} />;
  }

  return (
    <div className="space-y-6">
      {detail.error && !robot ? <ErrorState error={detail.error} onRetry={detail.refresh} /> : null}
      {health.error ? <ErrorState error={health.error} onRetry={health.refresh} compact /> : null}

      <section className="border border-slate-100 bg-slate-100 p-4 text-surface-950 sm:p-5">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-2 border-b border-white/15 pb-2">
          <div>
            <div className="text-[9px] uppercase tracking-[0.18em] text-white/45">
              [selected robot] signal path
            </div>
            <div className="mt-1 text-[12px] font-bold uppercase tracking-[0.12em]">
              {robotId} · {current ? current.risk_category.toLowerCase() : "awaiting"} risk
            </div>
          </div>
          <div className="font-mono text-[9px] text-white/45">
            {current ? `assessment ${formatUtc(current.assessment_timestamp)}` : "no assessment"}
          </div>
        </div>
        <Pipeline stages={stages} dark />
      </section>

      <div className="grid grid-cols-2 border-l border-t border-slate-700 sm:grid-cols-3">
        <ScoreStat
          label="Anomaly"
          value={current ? formatNumber(current.anomaly_score, 1) : "—"}
          detail={detected ? "above threshold" : "within range"}
          tone={detected ? "text-rose-300" : "text-emerald-300"}
        />
        <ScoreStat
          label="Maintenance risk"
          value={current ? formatNumber(current.maintenance_risk_score, 1) : "—"}
          detail={current?.risk_category ?? "no assessment"}
          tone={current ? riskTone(current.risk_category).text : "text-slate-100"}
        />
        <ScoreStat
          label="Health"
          value={current ? formatNumber(current.health_score, 0) : "—"}
          detail="0–100 composite"
          tone={healthTone(current?.health_score).text}
        />
      </div>

      {!current ? (
        <EmptyState
          title="No assessment yet"
          message="Start the simulator or send external telemetry, then wait for the next assessment window."
        />
      ) : (
        <>
          <section>
            <SectionHeading
              index="01-02"
              title="Ingest & normalize"
              description="Raw samples are mapped to a canonical seven-feature window. Missing channels are excluded, not imputed."
              action={
                <Link to={`/twin?robot=${encodeURIComponent(robotId)}`} className="link text-[10px]">
                  [open 3D twin]
                </Link>
              }
            />
            <div className="grid gap-3 xl:grid-cols-[1.35fr_1fr]">
              <Panel contentClassName="p-4">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <div className="mono-label">Joint angle history · 1h UTC</div>
                  <span className="text-[9px] text-slate-500">
                    {telemetry.data
                      ? `${telemetry.data.sample_count.toLocaleString("en-GB")} samples`
                      : "loading"}
                  </span>
                </div>
                {telemetry.error && !telemetry.data ? (
                  <ErrorState error={telemetry.error} onRetry={telemetry.refresh} compact />
                ) : telemetry.data ? (
                  <SeriesChart
                    data={telemetryChartData(telemetry.data.points, JOINT_SERIES)}
                    series={JOINT_SERIES}
                    unit="deg"
                    height={220}
                  />
                ) : (
                  <LoadingPanel rows={5} label="Loading telemetry" />
                )}
              </Panel>

              <Panel contentClassName="p-4">
                <dl className="divide-y divide-slate-800 text-[10px]">
                  <div className="flex justify-between gap-3 py-2">
                    <dt className="text-slate-500">Latest sample</dt>
                    <dd className="font-mono text-slate-300">
                      {robot?.latest_telemetry
                        ? formatUtc(robot.latest_telemetry.timestamp)
                        : "—"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-3 py-2">
                    <dt className="text-slate-500">Source</dt>
                    <dd className="uppercase tracking-[0.08em] text-slate-300">
                      {robot?.data_source ?? "—"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-3 py-2">
                    <dt className="text-slate-500">Data quality</dt>
                    <dd className="uppercase tracking-[0.08em] text-slate-300">
                      {robot?.latest_telemetry?.data_quality ?? "—"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-3 py-2">
                    <dt className="text-slate-500">Feature samples</dt>
                    <dd className="font-mono text-slate-300">{current.sample_count}</dd>
                  </div>
                </dl>
                <div className="mt-3">
                  <div className="mono-label">Missing channels</div>
                  {missing.length === 0 ? (
                    <div className="mt-1 text-[10px] text-emerald-300">[+] all channels present</div>
                  ) : (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {missing.map((signal) => (
                        <span
                          key={signal.label}
                          className="border border-amber-500/30 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.06em] text-amber-300"
                        >
                          [-] {signal.label}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </Panel>
            </div>
          </section>

          <section>
            <SectionHeading
              index="03"
              title="Anomaly prediction"
              description="Isolation Forest scores novelty against learned normal behavior. The threshold is a decision boundary, not a failure probability."
            />
            <div className="grid gap-3 xl:grid-cols-[1.35fr_1fr]">
              <Panel contentClassName="p-4">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <div className="mono-label">24h score trend · UTC</div>
                  <span className="font-mono text-[9px] text-slate-500">
                    threshold {formatNumber(threshold, 0)}
                  </span>
                </div>
                <SeriesChart
                  data={(health.data?.trend ?? []).map((point) => ({
                    time: Date.parse(point.timestamp),
                    anomaly_score: point.anomaly_score,
                    maintenance_risk_score: point.maintenance_risk_score,
                  }))}
                  series={SCORE_SERIES}
                  unit="score"
                  height={230}
                  yDomain={[0, 100]}
                  referenceLines={[
                    {
                      y: threshold ?? 62,
                      label: `anomaly ${formatNumber(threshold, 0)}`,
                      color: ACCENT.cyan,
                    },
                  ]}
                />
              </Panel>

              <Panel contentClassName="p-4">
                <div className="mono-label">Largest anomaly drivers</div>
                <div className="mt-3 space-y-3">
                  {current.anomaly_contributions
                    .filter((item) => item.available && (item.contribution_pct ?? 0) > 0)
                    .sort((a, b) => (b.contribution_pct ?? 0) - (a.contribution_pct ?? 0))
                    .slice(0, 5)
                    .map((driver) => (
                      <div key={driver.key}>
                        <div className="mb-1 flex items-baseline justify-between gap-2">
                          <span className="text-[10px] text-slate-300">{driver.label}</span>
                          <span className="font-mono text-[9px] text-slate-500">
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
                  {current.anomaly_contributions.every(
                    (item) => !item.available || (item.contribution_pct ?? 0) <= 0,
                  ) ? (
                    <p className="text-[10px] text-slate-500">
                      No positive anomaly drivers. The window is within learned range.
                    </p>
                  ) : null}
                </div>
                <p className="mt-3 border-t border-slate-800 pt-2 text-[9px] leading-relaxed text-slate-500">
                  Model ablation replaces one feature at a time with its reference median and
                  re-scores. It explains the model, not physical causality.
                </p>
              </Panel>
            </div>
          </section>

          <section>
            <SectionHeading
              index="04"
              title="Maintenance risk"
              description="A transparent weighted score prioritizes inspection. Missing evidence is excluded and remaining weights renormalize."
              action={<RiskBadge category={current.risk_category} />}
            />
            <Panel contentClassName="p-0">
              <div className="overflow-x-auto">
                <table className="table-base min-w-[720px]">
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
                      <tr key={component.key} className={component.available ? "" : "opacity-45"}>
                        <th scope="row" className="text-left font-medium text-slate-300">
                          {component.label}
                          {component.note ? (
                            <div className="mt-0.5 text-[9px] font-normal text-slate-500">
                              {component.note}
                            </div>
                          ) : null}
                        </th>
                        <td className="whitespace-nowrap font-mono text-[11px] tabular-nums">
                          {formatSignalValue(component.observed, component.unit, 2)}
                        </td>
                        <td className="whitespace-nowrap font-mono text-[11px] tabular-nums text-slate-500">
                          {formatSignalValue(component.reference, component.unit, 2)}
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
                            <span className="w-7 text-right font-mono text-[9px] text-slate-500">
                              {component.severity_pct === null
                                ? "—"
                                : `${formatNumber(component.severity_pct, 0)}%`}
                            </span>
                          </div>
                        </td>
                        <td className="font-mono text-[11px] tabular-nums text-slate-400">
                          {component.weight_pct === null
                            ? "—"
                            : `${formatNumber(component.weight_pct, 0)}%`}
                        </td>
                        <td className="font-mono text-[11px] tabular-nums text-slate-300">
                          {component.contribution === null
                            ? "—"
                            : formatNumber(component.contribution, 2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          </section>

          <section>
            <SectionHeading
              index="05"
              title="Maintenance action"
              description="Turn the score into a short human inspection list. This is prioritization, not an automatic stop or remaining-useful-life estimate."
              action={
                <Link to={`/operations?robot=${encodeURIComponent(robotId)}`} className="link text-[10px]">
                  [operations ledger]
                </Link>
              }
            />
            <div className="grid gap-3 xl:grid-cols-[1.2fr_1fr]">
              <Panel contentClassName="p-4">
                <div className="mono-label">Recommended inspection</div>
                <ol className="mt-2 space-y-2">
                  {current.recommended_inspection.map((item, index) => (
                    <li key={`${index}-${item}`} className="flex gap-2.5 text-[11px] leading-relaxed text-slate-300">
                      <span className="mt-0.5 font-mono text-[9px] text-cyan-300">
                        [{index + 1}]
                      </span>
                      {item}
                    </li>
                  ))}
                </ol>
              </Panel>

              <Panel contentClassName="p-4">
                <div className="mono-label">Assessment state</div>
                <dl className="mt-2 divide-y divide-slate-800 text-[10px]">
                  <div className="flex justify-between gap-3 py-2">
                    <dt className="text-slate-500">Detected</dt>
                    <dd className="text-right text-slate-300">{current.detected}</dd>
                  </div>
                  <div className="flex justify-between gap-3 py-2">
                    <dt className="text-slate-500">Onset</dt>
                    <dd className="text-right text-slate-300">{current.onset_text}</dd>
                  </div>
                  <div className="flex justify-between gap-3 py-2">
                    <dt className="text-slate-500">Anomaly frequency</dt>
                    <dd className="font-mono text-slate-300">
                      {formatNumber(current.anomaly_frequency * 100, 0)}%
                    </dd>
                  </div>
                  <div className="flex justify-between gap-3 py-2">
                    <dt className="text-slate-500">Active alerts</dt>
                    <dd className="font-mono text-slate-300">{health.data?.active_alerts ?? 0}</dd>
                  </div>
                </dl>
                {current.data_warnings.length > 0 ? (
                  <div className="mt-3">
                    <Notice tone="warning" title="Data warnings" icon={AlertTriangle}>
                      <ul className="list-disc space-y-1 pl-4">
                        {current.data_warnings.map((warning) => (
                          <li key={warning}>{warning}</li>
                        ))}
                      </ul>
                    </Notice>
                  </div>
                ) : null}
              </Panel>
            </div>
          </section>

          <Panel className="border-slate-700" contentClassName="flex flex-wrap items-center justify-between gap-3 p-4">
            <div>
              <div className="mono-label">[06] Explainable AI</div>
              <p className="mt-1 max-w-2xl text-[10px] leading-relaxed text-slate-500">
                Prediction reasons, risk charts, component formulas and model limitations are now
                on a dedicated tab.
              </p>
            </div>
            <Link
              to={`/explainability?robot=${encodeURIComponent(robotId)}`}
              className="link text-[10px]"
            >
              [open explanation]
            </Link>
          </Panel>
        </>
      )}

      {robot ? (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-700 pt-3 text-[9px] text-slate-500">
          <span>
            {robot.robot_id} · {robot.model} · {robot.dof} DOF · source {robot.data_source}
          </span>
          <span className="flex items-center gap-2">
            <StatusBadge status={robot.status} />
            <RiskBadge category={robot.risk_category} />
          </span>
        </div>
      ) : null}
    </div>
  );
}

export default function AnalysisPage() {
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
        eyebrow="Analysis"
        title="From signal to maintenance decision"
        description="The operational decision path for one robot: ingest, normalize, anomaly, risk and maintenance action. Open Explain AI for the evidence and formulas."
        actions={
          <RobotSelector
            robots={robots.data?.items ?? null}
            value={selected}
            onChange={onChange}
            id="analysis-robot"
          />
        }
      />

      {robots.error && !robots.data ? (
        <ErrorState error={robots.error} onRetry={robots.refresh} />
      ) : null}

      <AnalysisContent key={selected} robotId={selected} />
    </div>
  );
}
