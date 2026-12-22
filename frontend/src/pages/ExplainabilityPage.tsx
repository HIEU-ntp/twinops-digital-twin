import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  BookOpen,
  Info,
  Lightbulb,
  Sparkles,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import RobotSelector from "@/components/RobotSelector";
import { RiskContributionChart, RiskGauge } from "@/components/RiskCharts";
import SeriesChart, { type ChartSeries } from "@/components/SeriesChart";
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
} from "@/components/ui";
import { usePolling } from "@/hooks/usePolling";
import { cn, formatNumber, formatSignalValue, formatUtc, healthTone } from "@/lib/format";
import { ACCENT } from "@/lib/palette";
import type { Explanation, RiskComponent } from "@/types";

const RISK_MEDIUM_THRESHOLD = 30;
const RISK_HIGH_THRESHOLD = 60;

const COMPONENT_FORMULAS: Record<string, string> = {
  anomaly_frequency: "clip(f / 0.50, 0, 1)",
  temperature: "clip(ΔT / 12.0, 0, 1)",
  vibration: "clip(ΔV / 3.5, 0, 1)",
  current: "clip(spike / 0.20, 0, 1)",
  tracking: "clip(Δtracking / 1.2, 0, 1)",
  communication: "clip(comm / 0.18, 0, 1)",
  data_gap: "clip(gap / 0.25, 0, 1)",
};

const FEATURE_FORMULAS = [
  ["Temperature", "ΔT = mean(T) − baseline_T"],
  ["Vibration", "ΔV = mean(V) − baseline_V"],
  ["Current spike", "spike = count(I > I_threshold) / n"],
  ["Tracking error", "tracking = mean(|error|)"],
  ["Latency", "latency = mean(network latency)"],
  ["Communication", "comm = count(connection_ok = false) / n"],
  ["Data gap", "gap = clip(1 − n / expected_samples, 0, 1)"],
];

const RISK_TREND_SERIES: ChartSeries[] = [
  { key: "risk", label: "Maintenance risk", color: ACCENT.amber },
  { key: "health", label: "Health", color: ACCENT.emerald },
];

const ANOMALY_TREND_SERIES: ChartSeries[] = [
  { key: "anomaly", label: "Anomaly score", color: ACCENT.cyan },
];

function formatComponentValue(value: number | null, unit: string): string {
  return formatSignalValue(value, unit, 2);
}

function componentTone(component: RiskComponent): string {
  if (!component.available) return "text-slate-600";
  if ((component.severity_pct ?? 0) >= 67) return "text-rose-300";
  if ((component.severity_pct ?? 0) >= 34) return "text-amber-300";
  return "text-emerald-300";
}

function DarkStat({
  label,
  value,
  detail,
  tone = "text-slate-100",
}: {
  label: string;
  value: string;
  detail: string;
  tone?: string;
}) {
  return (
    <div className="border-b border-r border-white/15 p-3">
      <div className="text-[8px] uppercase tracking-[0.16em] text-white/40">{label}</div>
      <div className={cn("mt-1 text-[24px] font-bold leading-none tabular-nums", tone)}>{value}</div>
      <div className="mt-1 truncate text-[9px] text-white/40">{detail}</div>
    </div>
  );
}

function ReasonCard({
  label,
  title,
  detail,
  children,
  tone,
}: {
  label: string;
  title: string;
  detail: string;
  children?: ReactNode;
  tone?: string;
}) {
  return (
    <div className="border border-slate-700 p-3">
      <div className="mono-label">{label}</div>
      <div className={cn("mt-1 text-[12px] font-bold leading-snug", tone ?? "text-slate-100")}>
        {title}
      </div>
      <div className="mt-1 text-[9px] leading-relaxed text-slate-500">{detail}</div>
      {children ? <div className="mt-3">{children}</div> : null}
    </div>
  );
}

function FormulaLine({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 border-b border-slate-800 py-2 last:border-b-0 sm:grid-cols-[140px_minmax(0,1fr)] sm:gap-3">
      <div className="mono-label">{label}</div>
      <code className="break-words font-mono text-[10px] leading-relaxed text-slate-300">
        {children}
      </code>
    </div>
  );
}

function AssessmentSelect({
  items,
  value,
  onChange,
}: {
  items: Explanation[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="flex items-center gap-2 text-[9px] uppercase tracking-[0.1em] text-slate-500">
      Assessment
      <select
        className="select min-w-64 text-[10px] normal-case tracking-normal"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {items.map((item, index) => (
          <option key={item.assessment_timestamp} value={item.assessment_timestamp}>
            {formatUtc(item.assessment_timestamp)} · A {formatNumber(item.anomaly_score, 1)} · R{" "}
            {formatNumber(item.maintenance_risk_score, 1)}
            {index === 0 ? " · latest" : ""}
          </option>
        ))}
      </select>
    </label>
  );
}

function ExplainContent({ robotId }: { robotId: string }) {
  const explanations = usePolling(() => api.explanations(robotId, 20), 15000);
  const health = usePolling(() => api.health(robotId, 24), 15000);
  const [selectedTimestamp, setSelectedTimestamp] = useState<string | null>(null);

  const items = explanations.data?.items ?? [];
  const current =
    items.find((item) => item.assessment_timestamp === selectedTimestamp) ?? items[0] ?? null;

  const currentTimestamp = current?.assessment_timestamp ?? "";

  const drivers = useMemo(
    () =>
      current?.anomaly_contributions
        .filter(
          (item) =>
            item.available &&
            item.contribution_pct !== null &&
            (item.score_impact ?? 0) > 0,
        )
        .sort(
          (a, b) =>
            (b.score_impact ?? 0) - (a.score_impact ?? 0) ||
            (b.contribution_pct ?? 0) - (a.contribution_pct ?? 0),
        ) ?? [],
    [current],
  );

  const riskContributors = useMemo(
    () =>
      current?.risk_components
        .filter(
          (component) =>
            component.available &&
            component.contribution !== null &&
            component.contribution > 0,
        )
        .sort((a, b) => (b.contribution ?? 0) - (a.contribution ?? 0)) ?? [],
    [current],
  );

  const missingFeatures = current?.top_features.filter((feature) => !feature.available) ?? [];
  const topDriver = drivers[0] ?? null;
  const topDriverFeature = current?.top_features.find((feature) => feature.key === topDriver?.key);
  const topRisk = riskContributors[0] ?? null;
  const availableWeight =
    current?.risk_components
      .filter((component) => component.available)
      .reduce((sum, component) => sum + component.weight, 0) ?? 0;
  const contributionSum =
    current?.risk_components.reduce((sum, component) => sum + (component.contribution ?? 0), 0) ?? 0;
  const anomalyMargin = current ? current.anomaly_score - current.anomaly_threshold : 0;

  const riskTrend = (health.data?.trend ?? []).map((point) => ({
    time: Date.parse(point.timestamp),
    risk: point.maintenance_risk_score,
    health: point.health_score,
  }));
  const anomalyTrend = (health.data?.trend ?? []).map((point) => ({
    time: Date.parse(point.timestamp),
    anomaly: point.anomaly_score,
  }));

  if (explanations.loading && !explanations.data) {
    return (
      <div className="panel p-5">
        <LoadingPanel rows={9} label="Loading explanations" />
      </div>
    );
  }

  if (explanations.error && !explanations.data) {
    return <ErrorState error={explanations.error} onRetry={explanations.refresh} />;
  }

  if (!current) {
    return (
      <EmptyState
        title="No explanations available"
        message="The simulator or robot owner has not produced an assessment for this robot yet. Start the simulation or send telemetry, then wait for the next assessment cycle."
        icon={Sparkles}
      />
    );
  }

  const detected = current.anomaly_score >= current.anomaly_threshold;
  const riskGapToHigh = RISK_HIGH_THRESHOLD - current.maintenance_risk_score;

  return (
    <div className="space-y-6">
      {explanations.error ? (
        <ErrorState error={explanations.error} onRetry={explanations.refresh} compact />
      ) : null}
      {health.error ? (
        <ErrorState error={health.error} onRetry={health.refresh} compact />
      ) : null}

      <section className="border border-slate-100 bg-slate-100 p-4 text-surface-950 sm:p-5">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-2 border-b border-white/15 pb-2">
          <div>
            <div className="text-[9px] uppercase tracking-[0.18em] text-white/45">
              [explainable ai] selected assessment
            </div>
            <div className="mt-1 text-[12px] font-bold uppercase tracking-[0.12em]">
              {robotId} · {current.risk_category} risk
            </div>
          </div>
          <div className="font-mono text-[9px] text-white/45">
            {formatUtc(current.assessment_timestamp)}
          </div>
        </div>

        <div className="grid grid-cols-2 border-l border-t border-white/15 sm:grid-cols-4">
          <DarkStat
            label="Anomaly"
            value={formatNumber(current.anomaly_score, 1)}
            detail={`threshold ${formatNumber(current.anomaly_threshold, 1)}`}
            tone={detected ? "text-rose-300" : "text-emerald-300"}
          />
          <DarkStat
            label="Maintenance risk"
            value={formatNumber(current.maintenance_risk_score, 1)}
            detail={`${current.risk_category} · ${formatNumber(Math.abs(riskGapToHigh), 1)} pts ${
              riskGapToHigh > 0 ? "to High" : "above High"
            }`}
            tone={
              current.risk_category === "High"
                ? "text-rose-300"
                : current.risk_category === "Medium"
                  ? "text-amber-300"
                  : "text-emerald-300"
            }
          />
          <DarkStat
            label="Health"
            value={formatNumber(current.health_score, 0)}
            detail="0–100 composite"
            tone={healthTone(current.health_score).text}
          />
          <DarkStat
            label="Detection"
            value={detected ? "Flagged" : "In range"}
            detail={`${formatNumber(Math.abs(anomalyMargin), 1)} pts ${
              anomalyMargin >= 0 ? "above" : "below"
            } threshold`}
            tone={detected ? "text-rose-300" : "text-emerald-300"}
          />
        </div>

        <div className="mt-3 grid gap-2 font-mono text-[9px] leading-relaxed text-white/40 lg:grid-cols-3">
          <div>
            [risk] R = Σ severity × normalized weight × 100 ={" "}
            <span className="text-white/75">{formatNumber(current.maintenance_risk_score, 1)}</span>
          </div>
          <div>
            [health] H = clip(100 − 0.45R − 0.35A − penalty, 0, 100) ={" "}
            <span className="text-white/75">{formatNumber(current.health_score, 1)}</span>
          </div>
          <div>
            [anomaly] A = 100 × sigmoid(k × (median − decision)) ={" "}
            <span className="text-white/75">{formatNumber(current.anomaly_score, 1)}</span>
          </div>
        </div>
      </section>

      <section>
        <SectionHeading
          index="01"
          title="Prediction reasons"
          description="Read the decision in order: threshold comparison, dominant anomaly driver, dominant risk contributor and data coverage."
          action={
            <div className="flex flex-wrap items-end gap-3">
              <AssessmentSelect
                items={items}
                value={currentTimestamp}
                onChange={setSelectedTimestamp}
              />
              <Link
                to={`/analysis?robot=${encodeURIComponent(robotId)}`}
                className="link text-[10px]"
              >
                [full signal path]
              </Link>
            </div>
          }
        />

        <div className="grid gap-3 xl:grid-cols-[1.15fr_1fr]">
          <Panel title="Generated assessment" contentClassName="p-4">
            <p className="text-[11px] leading-relaxed text-slate-300">{current.narrative}</p>
            <dl className="mt-4 divide-y divide-slate-800 text-[10px]">
              <div className="flex justify-between gap-4 py-2">
                <dt className="text-slate-500">Decision</dt>
                <dd className="text-right text-slate-300">{current.detected}</dd>
              </div>
              <div className="flex justify-between gap-4 py-2">
                <dt className="text-slate-500">Onset</dt>
                <dd className="max-w-[70%] text-right text-slate-300">{current.onset_text}</dd>
              </div>
              <div className="flex justify-between gap-4 py-2">
                <dt className="text-slate-500">Anomaly frequency</dt>
                <dd className="font-mono text-slate-300">
                  {formatNumber(current.anomaly_frequency * 100, 1)}% of 24h assessments
                </dd>
              </div>
              <div className="flex justify-between gap-4 py-2">
                <dt className="text-slate-500">Window</dt>
                <dd className="font-mono text-slate-300">
                  {current.sample_count} samples · {formatUtc(current.window_start)} →{" "}
                  {formatUtc(current.window_end)}
                </dd>
              </div>
            </dl>
            <div className="mt-3">
              <div className="mono-label">Data warnings</div>
              {current.data_warnings.length > 0 ? (
                <ul className="mt-1 space-y-1 text-[9px] leading-relaxed text-amber-300/80">
                  {current.data_warnings.map((warning) => (
                    <li key={warning}>[-] {warning}</li>
                  ))}
                </ul>
              ) : (
                <div className="mt-1 text-[9px] text-emerald-300">
                  [+] No missing-signal warnings for this window.
                </div>
              )}
            </div>
          </Panel>

          <div className="grid content-start gap-3 sm:grid-cols-2">
            <ReasonCard
              label="[01] Anomaly driver"
              title={topDriver?.label ?? "No dominant driver"}
              detail={
                topDriver
                  ? `+${formatNumber(topDriver.score_impact, 1)} score points · ${formatNumber(
                      topDriver.contribution_pct,
                      1,
                    )}% of positive anomaly impact`
                  : "No feature increased the anomaly score above the configured threshold."
              }
              tone={topDriver ? "text-cyan-300" : "text-emerald-300"}
            >
              {topDriverFeature ? (
                <div className="space-y-1 text-[9px] leading-relaxed text-slate-500">
                  <div>
                    Observed {formatComponentValue(topDriverFeature.observed, topDriverFeature.unit)}{" "}
                    · baseline{" "}
                    {formatComponentValue(topDriverFeature.reference, topDriverFeature.unit)}
                  </div>
                  <div className="text-slate-600">
                    Ablation replaces this feature with its training median and re-scores the
                    window. Impact is not the raw observed delta.
                  </div>
                </div>
              ) : null}
            </ReasonCard>

            <ReasonCard
              label="[02] Risk contributor"
              title={topRisk?.label ?? "No positive risk component"}
              detail={
                topRisk
                  ? `${formatNumber(topRisk.contribution, 1)} of ${formatNumber(
                      current.maintenance_risk_score,
                      1,
                    )} points · ${formatNumber(topRisk.severity_pct, 0)}% severity`
                  : "No available risk component contributed positive points."
              }
              tone={topRisk ? componentTone(topRisk) : "text-emerald-300"}
            >
              {topRisk ? (
                <ProgressBar
                  value={topRisk.severity_pct}
                  barClassName={
                    (topRisk.severity_pct ?? 0) >= 67
                      ? "bg-rose-400"
                      : (topRisk.severity_pct ?? 0) >= 34
                        ? "bg-amber-400"
                        : "bg-emerald-400"
                  }
                  label={`${topRisk.label} severity`}
                />
              ) : null}
            </ReasonCard>

            <ReasonCard
              label="[03] Threshold margin"
              title={`${formatNumber(Math.abs(anomalyMargin), 1)} points ${
                anomalyMargin >= 0 ? "above" : "below"
              } anomaly threshold`}
              detail={`Anomaly ${formatNumber(current.anomaly_score, 1)} vs threshold ${formatNumber(
                current.anomaly_threshold,
                1,
              )}. This is a novelty boundary, not a failure probability.`}
              tone={detected ? "text-rose-300" : "text-emerald-300"}
            />

            <ReasonCard
              label="[04] Risk band"
              title={`${formatNumber(Math.abs(riskGapToHigh), 1)} points ${
                riskGapToHigh > 0 ? "below High" : "above High"
              }`}
              detail={`Risk ${formatNumber(current.maintenance_risk_score, 1)} with default bands: Low <30, Medium 30–<60, High ≥60.`}
              tone={
                current.risk_category === "High"
                  ? "text-rose-300"
                  : current.risk_category === "Medium"
                    ? "text-amber-300"
                    : "text-emerald-300"
              }
            />

            <ReasonCard
              label="[05] Coverage"
              title={`${missingFeatures.length} missing feature${
                missingFeatures.length === 1 ? "" : "s"
              }`}
              detail="Missing optional signals are excluded from risk and weights renormalize. The anomaly model imputes them with training reference values."
              tone={missingFeatures.length > 0 ? "text-amber-300" : "text-emerald-300"}
            >
              <div className="flex flex-wrap gap-1">
                {missingFeatures.length > 0 ? (
                  missingFeatures.map((feature) => (
                    <span
                      key={feature.key}
                      className="border border-amber-500/30 px-1.5 py-0.5 text-[8px] uppercase tracking-[0.06em] text-amber-300"
                    >
                      [-] {feature.label}
                    </span>
                  ))
                ) : (
                  <span className="text-[9px] text-emerald-300">[+] all channels present</span>
                )}
              </div>
            </ReasonCard>

            <ReasonCard
              label="[06] Health"
              title={`${formatNumber(current.health_score, 0)} / 100`}
              detail="Composite of risk, anomaly, data gaps and communication failures. Higher is healthier."
              tone={healthTone(current.health_score).text}
            >
              <ProgressBar
                value={current.health_score}
                barClassName={healthTone(current.health_score).bar}
                label="Health score"
              />
            </ReasonCard>
          </div>
        </div>
      </section>

      <section>
        <SectionHeading
          index="02"
          title="Risk prediction charts"
          description="The same assessment history as a trajectory, plus the component contribution that adds up to the current risk score."
          action={<RiskBadge category={current.risk_category} />}
        />
        <div className="grid gap-3 xl:grid-cols-2">
          <Panel
            title="24h risk and health trajectory"
            subtitle="Reference lines mark the default Medium (30) and High (60) risk bands."
            contentClassName="p-4"
          >
            <SeriesChart
              data={riskTrend}
              series={RISK_TREND_SERIES}
              unit="score"
              height={260}
              yDomain={[0, 100]}
              referenceLines={[
                {
                  y: RISK_HIGH_THRESHOLD,
                  label: `High ${RISK_HIGH_THRESHOLD}`,
                  color: ACCENT.rose,
                },
                {
                  y: RISK_MEDIUM_THRESHOLD,
                  label: `Medium ${RISK_MEDIUM_THRESHOLD}`,
                  color: ACCENT.amber,
                },
              ]}
              emptyMessage="No assessment trend in this range."
            />
          </Panel>

          <Panel
            title="24h anomaly trajectory"
            subtitle="The threshold is a decision boundary; it is not a calibrated failure probability."
            contentClassName="p-4"
          >
            <SeriesChart
              data={anomalyTrend}
              series={ANOMALY_TREND_SERIES}
              unit="score"
              height={260}
              yDomain={[0, 100]}
              referenceLines={[
                {
                  y: current.anomaly_threshold,
                  label: `threshold ${formatNumber(current.anomaly_threshold, 0)}`,
                  color: ACCENT.cyan,
                },
              ]}
              emptyMessage="No anomaly trend in this range."
            />
          </Panel>
        </div>

        <div className="mt-3 grid gap-3 xl:grid-cols-[1.4fr_1fr]">
          <Panel
            title="Risk contribution by component"
            subtitle="Bars sum to the current maintenance risk score. Missing evidence is excluded before weights renormalize."
            contentClassName="p-4"
          >
            <RiskContributionChart
              components={current.risk_components}
              score={current.maintenance_risk_score}
            />
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-2 text-[9px] text-slate-500">
              <span>
                Σ contributions ={" "}
                <span className="font-mono text-slate-300">{formatNumber(contributionSum, 1)}</span>
                {" · "}risk score ={" "}
                <span className="font-mono text-slate-300">
                  {formatNumber(current.maintenance_risk_score, 1)}
                </span>
              </span>
              <span>Available weight Wₐ = {formatNumber(availableWeight, 2)}</span>
            </div>
          </Panel>

          <Panel
            title="Risk score bands"
            subtitle="Current position between the default Low, Medium and High boundaries."
            contentClassName="p-4"
          >
            <RiskGauge score={current.maintenance_risk_score} category={current.risk_category} />
          </Panel>
        </div>
      </section>

      <section>
        <SectionHeading
          index="03"
          title="Calculation detail"
          description="Every score is a deterministic transformation of the current feature window and the selected assessment history."
        />
        <div className="grid gap-3 xl:grid-cols-[1.15fr_1fr]">
          <Panel title="Score formulas" contentClassName="p-4">
            <FormulaLine label="Anomaly">
              A = 100 × sigmoid(k × (median_decision − decision_function(x)))
            </FormulaLine>
            <FormulaLine label="Calibration">
              k = ln(0.85 / 0.15) / (median_decision − q05_decision)
            </FormulaLine>
            <FormulaLine label="Anomaly frequency">
              f = count(A ≥ anomaly_threshold) / N assessments in 24h
            </FormulaLine>
            <FormulaLine label="Risk severity">
              S_i = clip(raw_i / maximum_i, 0, 1)
            </FormulaLine>
            <FormulaLine label="Available weight">
              Wₐ = Σ w_i for components where evidence is available
            </FormulaLine>
            <FormulaLine label="Risk score">
              R = clip(Σ (S_i × w_i / Wₐ) × 100, 0, 100)
            </FormulaLine>
            <FormulaLine label="Health">
              H = clip(100 − 0.45R − 0.35A − 8g − 6 × max(0, c − 0.10), 0, 100)
            </FormulaLine>
            <p className="mt-3 text-[9px] leading-relaxed text-slate-500">
              R = maintenance risk, A = anomaly score, g = data-gap rate, c = communication
              failure rate. Risk categories use default bands Low &lt;30, Medium 30–&lt;60, High
              ≥60. Anomaly threshold defaults to 62.
            </p>
          </Panel>

          <Panel title="Feature formulas" contentClassName="p-4">
            <dl className="divide-y divide-slate-800">
              {FEATURE_FORMULAS.map(([label, formula]) => (
                <div
                  key={label}
                  className="grid gap-1 py-2 sm:grid-cols-[112px_minmax(0,1fr)] sm:gap-3"
                >
                  <dt className="text-[9px] uppercase tracking-[0.08em] text-slate-500">
                    {label}
                  </dt>
                  <dd className="break-words font-mono text-[10px] text-slate-300">{formula}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-3 border border-slate-700 bg-surface-900 p-2 text-[9px] leading-relaxed text-slate-500">
              <div className="mono-label">Availability rule</div>
              A signal is available when at least two samples and at least 50% of the window
              contain it. Missing optional evidence is never treated as zero for risk.
            </div>
          </Panel>
        </div>

        <Panel
          className="mt-3"
          title="Component calculation"
          subtitle="Observed value, baseline, severity cap, normalized weight and points contributed."
          contentClassName="p-0"
        >
          <div className="overflow-x-auto">
            <table className="table-base min-w-[920px]">
              <thead>
                <tr>
                  <th scope="col">Component</th>
                  <th scope="col">Severity formula</th>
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
                    <td className="whitespace-nowrap font-mono text-[10px] text-slate-400">
                      {COMPONENT_FORMULAS[component.key] ?? "—"}
                    </td>
                    <td className="whitespace-nowrap font-mono text-[10px] tabular-nums">
                      {formatComponentValue(component.observed, component.unit)}
                    </td>
                    <td className="whitespace-nowrap font-mono text-[10px] tabular-nums text-slate-500">
                      {formatComponentValue(component.reference, component.unit)}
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
                        <span className="w-9 text-right font-mono text-[9px] text-slate-500">
                          {component.severity_pct === null
                            ? "—"
                            : `${formatNumber(component.severity_pct, 0)}%`}
                        </span>
                      </div>
                    </td>
                    <td className="font-mono text-[10px] tabular-nums text-slate-400">
                      {component.weight_pct === null
                        ? "—"
                        : `${formatNumber(component.weight_pct, 1)}%`}
                    </td>
                    <td className="font-mono text-[10px] tabular-nums text-slate-300">
                      {component.contribution === null
                        ? "—"
                        : `${formatNumber(component.contribution, 1)} pts`}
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
          index="04"
          title="Feature evidence"
          description="Observed value versus learned baseline. The anomaly impact comes from model ablation; the risk contribution comes from the weighted risk formula."
        />
        <Panel contentClassName="p-0">
          <div className="overflow-x-auto">
            <table className="table-base min-w-[760px]">
              <thead>
                <tr>
                  <th scope="col">Feature</th>
                  <th scope="col">Observed</th>
                  <th scope="col">Baseline</th>
                  <th scope="col">Delta</th>
                  <th scope="col">Anomaly impact</th>
                  <th scope="col">Risk points</th>
                </tr>
              </thead>
              <tbody>
                {current.top_features.map((feature) => {
                  const delta =
                    feature.observed !== null && feature.reference !== null
                      ? feature.observed - feature.reference
                      : null;
                  return (
                    <tr key={feature.key} className={feature.available ? "" : "opacity-45"}>
                      <th scope="row" className="text-left font-medium text-slate-300">
                        {feature.label}
                        <span className="ml-1 text-[9px] text-slate-500">{feature.unit}</span>
                      </th>
                      <td className="whitespace-nowrap font-mono text-[10px] tabular-nums">
                        {formatComponentValue(feature.observed, feature.unit)}
                      </td>
                      <td className="whitespace-nowrap font-mono text-[10px] tabular-nums text-slate-500">
                        {formatComponentValue(feature.reference, feature.unit)}
                      </td>
                      <td className="whitespace-nowrap font-mono text-[10px] tabular-nums">
                        {delta === null ? (
                          <span className="text-slate-600">—</span>
                        ) : (
                          <span
                            className={cn(
                              "inline-flex items-center gap-0.5",
                              delta > 0 ? "text-rose-300/80" : "text-emerald-300/80",
                            )}
                          >
                            {delta > 0 ? (
                              <ArrowUpRight className="h-2.5 w-2.5" aria-hidden="true" />
                            ) : (
                              <ArrowDownRight className="h-2.5 w-2.5" aria-hidden="true" />
                            )}
                            {formatComponentValue(Math.abs(delta), feature.unit)}
                          </span>
                        )}
                      </td>
                      <td className="font-mono text-[10px] tabular-nums">
                        {feature.anomaly_score_impact === null
                          ? "—"
                          : `+${formatNumber(feature.anomaly_score_impact, 1)} pts`}
                        <span className="ml-1 text-[9px] text-slate-600">
                          {feature.anomaly_contribution_pct === null
                            ? ""
                            : `(${formatNumber(feature.anomaly_contribution_pct, 0)}%)`}
                        </span>
                      </td>
                      <td className="font-mono text-[10px] tabular-nums text-slate-300">
                        {feature.risk_contribution === null
                          ? "—"
                          : `${formatNumber(feature.risk_contribution, 1)} pts`}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      </section>

      <section>
        <SectionHeading
          index="05"
          title="Action and limitations"
          description="Turn the evidence into a human inspection list, then read the model limits before acting."
          action={
            <Link
              to={`/operations?robot=${encodeURIComponent(robotId)}`}
              className="link text-[10px]"
            >
              [operations ledger]
            </Link>
          }
        />
        <div className="grid gap-3 xl:grid-cols-[1.15fr_1fr]">
          <Panel title="Recommended inspection" contentClassName="p-4">
            <ol className="space-y-2">
              {current.recommended_inspection.map((item, index) => (
                <li
                  key={`${index}-${item}`}
                  className="flex gap-2.5 text-[11px] leading-relaxed text-slate-300"
                >
                  <span className="mt-0.5 font-mono text-[9px] text-cyan-300">[{index + 1}]</span>
                  {item}
                </li>
              ))}
            </ol>
          </Panel>

          <div className="space-y-3">
            {current.data_warnings.length > 0 ? (
              <Notice tone="warning" title="Data warnings" icon={AlertTriangle}>
                <ul className="list-disc space-y-1 pl-4">
                  {current.data_warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              </Notice>
            ) : (
              <Notice tone="success" title="Data quality" icon={Info}>
                No missing-signal or coverage warnings for this assessment window.
              </Notice>
            )}

            <Panel title="Model limitations" contentClassName="p-4">
              <ul className="space-y-2 text-[10px] leading-relaxed text-slate-400">
                {current.model_notes.map((note) => (
                  <li key={note} className="flex gap-2">
                    <Lightbulb
                      className="mt-0.5 h-3 w-3 shrink-0 text-slate-600"
                      aria-hidden="true"
                    />
                    {note}
                  </li>
                ))}
              </ul>
              <div className="mt-3 border-t border-slate-800 pt-2 text-[9px] leading-relaxed text-slate-500">
                <BookOpen className="mr-1 inline h-3 w-3" aria-hidden="true" />
                Ablation explains model behavior, not physical causality. Risk is an inspection
                priority, not remaining useful life.
              </div>
            </Panel>
          </div>
        </div>
      </section>
    </div>
  );
}

function HeaderBadge() {
  return (
    <span className="inline-flex items-center gap-1.5 border border-slate-700 px-2 py-1 text-[9px] uppercase tracking-[0.08em] text-slate-500">
      <Sparkles className="h-3 w-3 text-cyan-300" aria-hidden="true" />
      Model ablation · not SHAP
    </span>
  );
}

export default function ExplainabilityPage() {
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
        eyebrow="Explainable AI"
        title="Why this prediction?"
        description="Reasons, charts and formulas behind one assessment: anomaly novelty, risk weighting, health composition, data warnings and the next human action."
        actions={
          <>
            <HeaderBadge />
            <RobotSelector
              robots={robots.data?.items ?? null}
              value={selected}
              onChange={onChange}
              id="xai-robot"
            />
          </>
        }
      />

      {robots.error && !robots.data ? (
        <ErrorState error={robots.error} onRetry={robots.refresh} />
      ) : null}

      <ExplainContent key={selected} robotId={selected} />
    </div>
  );
}
