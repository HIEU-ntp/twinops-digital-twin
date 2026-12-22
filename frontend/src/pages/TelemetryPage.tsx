import { Activity, Database, RefreshCw, Timer } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import RobotSelector from "@/components/RobotSelector";
import SeriesChart, { telemetryChartData, type ChartSeries } from "@/components/SeriesChart";
import {
  EmptyState,
  ErrorState,
  LoadingPanel,
  MetricCard,
  Notice,
  PageHeader,
  Panel,
} from "@/components/ui";
import { usePolling } from "@/hooks/usePolling";
import {
  cn,
  formatChartDay,
  formatDurationShort,
  formatInteger,
  formatUtc,
} from "@/lib/format";
import { ACCENT, JOINT_COLORS, VELOCITY_COLORS } from "@/lib/palette";
import type { SignalCatalogItem, TelemetryRange } from "@/types";

const RANGES: Array<{ value: TelemetryRange; label: string }> = [
  { value: "15m", label: "15 min" },
  { value: "1h", label: "1 hour" },
  { value: "24h", label: "24 hours" },
  { value: "7d", label: "7 days" },
];

const GROUP_NOTES: Record<string, string> = {
  "Joint angles": "Joint positions; changes here directly influence the kinematic twin.",
  "Joint velocities": "Angular speed per joint. Spikes may accompany abrupt motion.",
  "Tracking error": "Difference between commanded and achieved joint position.",
  Current: "Simulated motor current draw. Repetitive spikes can indicate mechanical load.",
  Temperature: "Simulated servo temperature trend.",
  Vibration: "Simulated structural vibration magnitude.",
  Communication: "Round-trip communication latency; gaps indicate connection problems.",
  "Connection & data quality": "Connection success ratio and sample density per bucket.",
};

const DEFAULT_SIGNALS = [
  "j1",
  "j2",
  "j3",
  "j4",
  "j5",
  "j6",
  "temperature_c",
  "vibration_mm_s",
  "tracking_error_deg",
  "latency_ms",
  "connection_ok_ratio",
];

function seriesColor(signal: SignalCatalogItem): string {
  const match = /^([jv])(\d)$/.exec(signal.key);
  if (match) {
    const index = Number(match[2]) - 1;
    return match[1] === "j" ? JOINT_COLORS[index] ?? ACCENT.cyan : VELOCITY_COLORS[index] ?? ACCENT.blue;
  }
  switch (signal.key) {
    case "temperature_c":
      return ACCENT.amber;
    case "vibration_mm_s":
      return ACCENT.violet;
    case "current_a":
      return ACCENT.rose;
    case "tracking_error_deg":
      return ACCENT.blue;
    case "latency_ms":
      return ACCENT.emerald;
    case "connection_ok_ratio":
      return ACCENT.cyan;
    default:
      return ACCENT.cyan;
  }
}

function signalToSeries(signal: SignalCatalogItem): ChartSeries {
  return {
    key: signal.key,
    label: signal.label,
    color: seriesColor(signal),
    scale: signal.unit === "%" ? 100 : 1,
  };
}

function TelemetryContent({
  robotId,
  range,
}: {
  robotId: string;
  range: TelemetryRange;
}) {
  const { data, error, loading, refresh } = usePolling(
    () => api.telemetry(robotId, range),
    10000,
  );
  const [selectedKeys, setSelectedKeys] = useState<Set<string>>(() => new Set(DEFAULT_SIGNALS));

  const signals = data?.signals ?? [];
  const groups = useMemo(() => {
    const map = new Map<string, SignalCatalogItem[]>();
    for (const signal of signals) {
      const list = map.get(signal.group) ?? [];
      list.push(signal);
      map.set(signal.group, list);
    }
    return Array.from(map.entries());
  }, [signals]);

  const activeSignals = signals.filter((signal) => selectedKeys.has(signal.key));
  const activeGroups = groups
    .map(([group, groupSignals]) => ({
      group,
      signals: groupSignals.filter((signal) => selectedKeys.has(signal.key)),
    }))
    .filter((entry) => entry.signals.length > 0);

  const toggle = (key: string) => {
    setSelectedKeys((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const selectAll = () => setSelectedKeys(new Set(signals.map((signal) => signal.key)));
  const selectDefault = () => setSelectedKeys(new Set(DEFAULT_SIGNALS));
  const clearAll = () => setSelectedKeys(new Set());

  if (loading && !data) {
    return (
      <div className="panel p-5">
        <LoadingPanel rows={8} label="Loading telemetry" />
      </div>
    );
  }

  if (error && !data) {
    return <ErrorState error={error} onRetry={refresh} />;
  }

  if (!data) return null;

  const tickFormatter = range === "7d" ? formatChartDay : undefined;

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Selected window"
          value={data.range_label}
          hint={`${formatUtc(data.from_timestamp)} → ${formatUtc(data.to_timestamp)}`}
          help="The time range currently aggregated, including its UTC start and end timestamps."
          icon={Timer}
        />
        <MetricCard
          label="Bucket size"
          value={formatDurationShort(data.bucket_seconds)}
          hint={`${data.points.length.toLocaleString("en-GB")} aggregated points`}
          help="Aggregation interval used to convert raw samples into chart points. Longer ranges use larger buckets."
          icon={Activity}
        />
        <MetricCard
          label="Raw samples"
          value={formatInteger(data.sample_count)}
          hint="Rows aggregated in this window"
          help="Number of stored telemetry rows aggregated in the selected window."
          icon={Database}
        />
        <MetricCard
          label="Source"
          value={<span className="capitalize">{data.source}</span>}
          hint={data.simulated ? "Synthetic values, labeled as simulated" : "External provider"}
          help="Where this telemetry came from: external for a real provider, mock for the synthetic simulator."
          icon={RefreshCw}
        />
      </div>

      {error ? (
        <ErrorState error={error} onRetry={refresh} compact />
      ) : null}

      <Panel
        title="Signals"
        subtitle="Select one or more signals. Charts are grouped by measurement unit so scales are never mixed."
        action={
          <div className="flex flex-wrap gap-2">
            <span className="self-center text-[10px] text-slate-500">
              {selectedKeys.size} selected
            </span>
            <button type="button" className="btn btn-ghost btn-sm" onClick={selectDefault}>
              Default
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={selectAll}>
              All
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={clearAll}>
              Clear
            </button>
          </div>
        }
      >
        <div className="space-y-4">
          {groups.map(([group, groupSignals]) => (
            <fieldset key={group}>
              <legend className="mb-2 flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
                {group}
                <span className="font-normal normal-case tracking-normal text-slate-600">
                  {GROUP_NOTES[group] ?? ""}
                </span>
              </legend>
              <div className="flex flex-wrap gap-1.5">
                {groupSignals.map((signal) => {
                  const active = selectedKeys.has(signal.key);
                  return (
                    <label
                      key={signal.key}
                      className={cn(
                        "flex cursor-pointer items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] transition-colors",
                        active
                          ? "border-cyan-400/30 bg-cyan-400/10 text-cyan-100"
                          : "border-slate-700/70 bg-slate-950/40 text-slate-400 hover:border-slate-600",
                      )}
                    >
                      <input
                        type="checkbox"
                        className="h-3 w-3 accent-cyan-400"
                        checked={active}
                        onChange={() => toggle(signal.key)}
                      />
                      {signal.label}
                      <span className="text-[9px] text-slate-500">{signal.unit}</span>
                    </label>
                  );
                })}
              </div>
            </fieldset>
          ))}
        </div>
      </Panel>

      {activeSignals.length === 0 ? (
        <EmptyState
          title="No signals selected"
          message="Select at least one signal above to render its time series."
          icon={Activity}
        />
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          {activeGroups.map(({ group, signals: groupSignals }) => {
            const connection = groupSignals.filter(
              (signal) => signal.key === "connection_ok_ratio",
            );
            const samples = groupSignals.filter((signal) => signal.key === "sample_count");
            const standard = groupSignals.filter(
              (signal) => signal.key !== "connection_ok_ratio" && signal.key !== "sample_count",
            );
            const wide = group === "Joint angles" || group === "Joint velocities";
            return (
              <Panel
                key={group}
                title={group}
                subtitle={GROUP_NOTES[group]}
                className={wide ? "xl:col-span-2" : undefined}
                action={
                  <span className="text-[10px] uppercase tracking-[0.1em] text-slate-500">
                    {groupSignals.map((signal) => signal.unit).filter((unit, index, arr) => arr.indexOf(unit) === index).join(" / ")}
                  </span>
                }
              >
                <div className="space-y-4">
                  {standard.length > 0 ? (
                    <SeriesChart
                      data={telemetryChartData(
                        data.points,
                        standard.map(signalToSeries),
                      )}
                      series={standard.map(signalToSeries)}
                      unit={standard[0]?.unit ?? ""}
                      height={wide ? 300 : 250}
                      tickFormatter={tickFormatter}
                    />
                  ) : null}
                  {connection.length > 0 ? (
                    <div>
                      <div className="mb-1 text-[10px] font-medium uppercase tracking-[0.12em] text-slate-500">
                        Connection success (%)
                      </div>
                      <SeriesChart
                        data={telemetryChartData(data.points, connection.map(signalToSeries))}
                        series={connection.map(signalToSeries)}
                        unit="%"
                        height={220}
                        yDomain={[0, 100]}
                        tickFormatter={tickFormatter}
                      />
                    </div>
                  ) : null}
                  {samples.length > 0 ? (
                    <div>
                      <div className="mb-1 text-[10px] font-medium uppercase tracking-[0.12em] text-slate-500">
                        Samples per bucket
                      </div>
                      <SeriesChart
                        data={telemetryChartData(data.points, samples.map(signalToSeries))}
                        series={samples.map(signalToSeries)}
                        unit="samples"
                        height={220}
                        tickFormatter={tickFormatter}
                      />
                    </div>
                  ) : null}
                </div>
              </Panel>
            );
          })}
        </div>
      )}

      <Notice tone="info" title="Coverage & interpretation">
        {data.coverage_note} Buckets aggregate raw simulated samples; gaps are shown as missing
        points rather than zero values. Connection and data-quality signals are not physics
        measurements. Use the range control to change the aggregation window.
      </Notice>
    </div>
  );
}

export default function TelemetryPage() {
  const [params, setParams] = useSearchParams();
  const robots = usePolling(() => api.robots(), 15000);
  const requested = params.get("robot") ?? "Robot-01";
  const [selected, setSelected] = useState(requested);
  const [range, setRange] = useState<TelemetryRange>("1h");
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
        eyebrow="Telemetry explorer"
        title="Raw signal history"
        description="Explore simulated telemetry at four time ranges. All charts are separated by unit and use UTC timestamps."
        actions={
          <>
            <RobotSelector
              robots={robots.data?.items ?? null}
              value={selected}
              onChange={onChange}
              id="telemetry-robot"
            />
            <div
              className="flex self-end rounded-lg border border-slate-700/80 bg-slate-950/50 p-0.5"
              role="group"
              aria-label="Telemetry time range"
            >
              {RANGES.map((item) => (
                <button
                  key={item.value}
                  type="button"
                  aria-pressed={range === item.value}
                  onClick={() => setRange(item.value)}
                  className={cn(
                    "rounded-md px-2.5 py-1.5 text-[11px] font-medium transition-colors",
                    range === item.value
                      ? "bg-cyan-400/15 text-cyan-200"
                      : "text-slate-400 hover:bg-slate-800 hover:text-slate-200",
                  )}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </>
        }
      />

      {robots.error && !robots.data ? (
        <ErrorState error={robots.error} onRetry={robots.refresh} />
      ) : null}

      <TelemetryContent key={`${selected}-${range}`} robotId={selected} range={range} />
    </div>
  );
}
