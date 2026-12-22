import {
  Bell,
  CircleDot,
  Gauge,
  Link2,
  Play,
  RefreshCw,
  Square,
  Thermometer,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import RobotArm3D from "@/components/RobotArm3D";
import RobotSelector from "@/components/RobotSelector";
import SeriesChart, { telemetryChartData, type ChartSeries } from "@/components/SeriesChart";
import {
  EmptyState,
  ErrorState,
  HelpTip,
  LoadingPanel,
  MetricCard,
  Notice,
  PageHeader,
  Panel,
  ProgressBar,
  RiskBadge,
  StatusBadge,
} from "@/components/ui";
import { usePolling } from "@/hooks/usePolling";
import { useRobotStream } from "@/hooks/useRobotStream";
import {
  cn,
  formatNumber,
  formatRelative,
  formatUtc,
  formatUtcTime,
  healthTone,
} from "@/lib/format";
import { JOINT_COLORS } from "@/lib/palette";
import type { LatestTelemetry, RobotDetail, TelemetryResponse } from "@/types";

const JOINT_SERIES: ChartSeries[] = JOINT_COLORS.map((color, index) => ({
  key: `j${index + 1}`,
  label: `J${index + 1}`,
  color,
}));

function valueFor(
  telemetry: LatestTelemetry | null,
  key: string,
): number | null | undefined {
  if (!telemetry) return null;
  return (telemetry as unknown as Record<string, number | null | undefined>)[key];
}


function TwinContent({ robotId }: { robotId: string }) {
  const detail = usePolling(() => api.robot(robotId), 5000);
  const telemetry = usePolling(() => api.telemetry(robotId, "15m"), 10000);
  const [liveStreamEnabled, setLiveStreamEnabled] = useState(true);
  const robot = detail.data;
  const isExternal = robot?.simulated === false;
  const stream = useRobotStream(robotId, isExternal && liveStreamEnabled);
  // SSE pose carries joints only; merge with polled latest so AGV fields survive.
  const jointSource = {
    ...(robot?.latest_telemetry ?? {}),
    ...(stream.pose ?? {}),
  };
  const liveJoints = {
    j1: jointSource?.j1 ?? null,
    j2: jointSource?.j2 ?? null,
    j3: jointSource?.j3 ?? null,
    j4: jointSource?.j4 ?? null,
    j5: jointSource?.j5 ?? null,
    j6: jointSource?.j6 ?? null,
  };
  const streamLabel =
    stream.status === "live"
      ? "stream live"
      : stream.status === "stale"
        ? "stream stale"
        : stream.status === "error"
          ? "stream reconnecting"
          : stream.status === "connecting"
            ? "stream connecting"
            : "polling";

  return (
    <div className="space-y-4">
      {detail.error && !detail.data ? (
        <ErrorState error={detail.error} onRetry={detail.refresh} />
      ) : null}
      {detail.loading && !detail.data ? (
        <div className="panel p-5">
          <LoadingPanel rows={8} label="Loading robot twin" />
        </div>
      ) : null}

      {robot ? (
        <>
          <div className="space-y-4">
            <Panel
              title={`${robot.robot_id} · kinematic twin`}
              subtitle={
                robot.platform === "composite"
                  ? "No separate pedestal — the arm is bolted straight onto the myAGV 2023 deck at 90° to the chassis axis. Drag to orbit; the URDF model is a preview, not a control surface."
                  : "Live joint state from the latest telemetry sample. Drag to orbit; the URDF model is a preview, not a control surface."
              }
              action={
                <span className="flex items-center gap-2">
                  {isExternal ? (
                    <button
                      type="button"
                      onClick={() => setLiveStreamEnabled((value) => !value)}
                      aria-pressed={liveStreamEnabled}
                      title={
                        liveStreamEnabled
                          ? "Stop the live SSE pose stream and fall back to polled telemetry"
                          : "Start the live SSE pose stream"
                      }
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-[4px] border px-2 py-1 text-[9px] font-medium uppercase tracking-[0.08em] transition-colors",
                        liveStreamEnabled
                          ? "border-emerald-700 bg-emerald-950/40 text-emerald-300 hover:border-emerald-500"
                          : "border-slate-700 bg-surface-950/90 text-slate-300 hover:border-slate-500 hover:text-slate-100",
                      )}
                    >
                      {liveStreamEnabled ? (
                        <Square className="h-3 w-3" aria-hidden="true" />
                      ) : (
                        <Play className="h-3 w-3" aria-hidden="true" />
                      )}
                      {liveStreamEnabled ? "Stop live" : "Stream live"}
                    </button>
                  ) : null}
                  <Link
                    to={`/analysis?robot=${encodeURIComponent(robot.robot_id)}`}
                    className="link text-[10px]"
                  >
                    [analysis path]
                  </Link>
                  <span
                    className={cn(
                      "inline-flex items-center gap-1 text-[9px] uppercase tracking-[0.1em]",
                      stream.status === "live"
                        ? "text-emerald-300"
                        : stream.status === "stale" || stream.status === "error"
                          ? "text-amber-300"
                          : "text-slate-500",
                    )}
                  >
                    <span
                      className={cn(
                        "h-1 w-1 rounded-full",
                        stream.status === "live"
                          ? "bg-emerald-400"
                          : stream.status === "stale" || stream.status === "error"
                            ? "bg-amber-400"
                            : "bg-slate-500",
                      )}
                    />
                    {streamLabel}
                  </span>
                  {robot.simulated === false && stream.status !== "live" ? (
                    <button
                      type="button"
                      onClick={stream.reconnect}
                      className="link text-[10px]"
                      title="Reopen the SSE pose stream"
                    >
                      [reconnect]
                    </button>
                  ) : null}
                  <StatusBadge status={robot.status} />
                  <RiskBadge category={robot.risk_category} />
                </span>
              }
              contentClassName="p-2 sm:p-3"
            >
              <RobotArm3D
                joints={liveJoints}
                riskCategory={robot.risk_category}
                platform={robot.platform === "composite" ? "composite" : "arm"}
                agvPose={
                  robot.platform === "composite" &&
                  jointSource?.pose_x_m != null &&
                  jointSource?.pose_y_m != null
                    ? {
                        x: jointSource.pose_x_m,
                        y: jointSource.pose_y_m,
                        yaw: jointSource.pose_yaw_rad ?? 0,
                      }
                    : null
                }
                streamStatus={
                  stream.status === "live"
                    ? "live"
                    : stream.status === "stale"
                      ? "stale"
                      : "fallback"
                }
                heightClassName="h-[58vh] min-h-[440px] sm:h-[70vh] sm:min-h-[560px]"
              />
              {robot.platform === "composite" ? (
                <div className="mt-2 grid gap-2 sm:grid-cols-5">
                  <div className="border border-slate-700 bg-surface-900 px-2.5 py-2 sm:col-span-1">
                    <div className="text-[9px] uppercase tracking-[0.14em] text-slate-500">
                      Mount
                    </div>
                    <div className="mt-0.5 text-xs text-slate-200">
                      No base · direct on AGV
                    </div>
                  </div>
                  <div className="border border-slate-700 bg-surface-900 px-2.5 py-2">
                    <div className="text-[9px] uppercase tracking-[0.14em] text-slate-500">
                      AGV pose
                    </div>
                    <div className="mt-0.5 text-xs text-slate-200">
                      {jointSource?.pose_x_m != null && jointSource?.pose_y_m != null
                        ? `${jointSource.pose_x_m.toFixed(2)}, ${jointSource.pose_y_m.toFixed(2)} m`
                        : "—"}
                    </div>
                  </div>
                  <div className="border border-slate-700 bg-surface-900 px-2.5 py-2">
                    <div className="text-[9px] uppercase tracking-[0.14em] text-slate-500">
                      Battery
                    </div>
                    <div className="mt-0.5 text-xs text-slate-200">
                      {jointSource?.battery_pct != null
                        ? `${jointSource.battery_pct.toFixed(0)}%${jointSource.charging ? " · charging" : ""}`
                        : "—"}
                    </div>
                  </div>
                  <div className="border border-slate-700 bg-surface-900 px-2.5 py-2">
                    <div className="text-[9px] uppercase tracking-[0.14em] text-slate-500">
                      Nav
                    </div>
                    <div className="mt-0.5 text-xs capitalize text-slate-200">
                      {jointSource?.nav_state ?? robot.mode ?? "—"}
                    </div>
                  </div>
                  <div className="border border-slate-700 bg-surface-900 px-2.5 py-2">
                    <div className="text-[9px] uppercase tracking-[0.14em] text-slate-500">
                      Classification
                    </div>
                    <div className="mt-0.5 truncate text-xs text-slate-200">
                      {jointSource?.classification_label
                        ? `${jointSource.classification_label}${
                            jointSource.classification_confidence != null
                              ? ` · ${(jointSource.classification_confidence * 100).toFixed(0)}%`
                              : ""
                          }`
                        : "—"}
                    </div>
                  </div>
                </div>
              ) : null}
              <div className="mt-2 grid gap-2 sm:grid-cols-3">
                <div className="border border-slate-700 bg-surface-900 px-2.5 py-2">
                  <div className="text-[9px] uppercase tracking-[0.14em] text-slate-500">
                    Task
                  </div>
                  <div className="mt-0.5 truncate text-xs text-slate-200">
                    {robot.task ?? "—"}
                  </div>
                </div>
                <div className="border border-slate-700 bg-surface-900 px-2.5 py-2">
                  <div className="text-[9px] uppercase tracking-[0.14em] text-slate-500">
                    Mode
                  </div>
                  <div className="mt-0.5 text-xs text-slate-200">{robot.mode ?? "—"}</div>
                </div>
                <div className="border border-slate-700 bg-surface-900 px-2.5 py-2">
                  <div className="text-[9px] uppercase tracking-[0.14em] text-slate-500">
                    Data source
                  </div>
                  <div className="mt-0.5 text-xs capitalize text-slate-200">
                    {robot.data_source}
                  </div>
                </div>
              </div>
              {robot.latest_synthetic_label ? (
                <div className="mt-3">
                  <Notice tone="warning" title="Active synthetic injection">
                    Scenario label <span className="font-mono">{robot.latest_synthetic_label}</span>{" "}
                    is present in the latest generated sample. This is not a real fault.
                  </Notice>
                </div>
              ) : null}
            </Panel>

            <div className="space-y-4">
              <Panel
                title="Condition snapshot"
                subtitle={`Snapshot ${formatUtc(robot.last_telemetry_at)}`}
                action={
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => {
                      detail.refresh();
                      telemetry.refresh();
                    }}
                    aria-label="Refresh robot data"
                  >
                    <RefreshCw
                      className={cn("h-3.5 w-3.5", detail.refreshing && "animate-spin")}
                      aria-hidden="true"
                    />
                  </button>
                }
              >
                <div className="mb-4 flex items-end justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-1 text-[10px] uppercase tracking-[0.14em] text-slate-500">
                      Health score
                      <HelpTip
                        align="left"
                        label="About health score"
                        text="0–100 composite score derived from maintenance risk, anomaly score, communication and data coverage. Higher is healthier."
                      />
                    </div>
                    <div className="mt-1 flex items-baseline gap-1.5">
                      <span
                        className={cn(
                          "text-4xl font-semibold tabular-nums",
                          healthTone(robot.health_score).text,
                        )}
                      >
                        {robot.health_score === null
                          ? "—"
                          : formatNumber(robot.health_score, 0)}
                      </span>
                      <span className="text-xs text-slate-500">/ 100</span>
                    </div>
                  </div>
                  <RiskBadge category={robot.risk_category} />
                </div>
                <ProgressBar
                  value={robot.health_score}
                  barClassName={healthTone(robot.health_score).bar}
                  label="Health score"
                />
                <div className="mt-4 grid grid-cols-2 gap-3">
                  <MetricCard
                    label="Anomaly"
                    value={
                      robot.anomaly_score === null
                        ? "—"
                        : formatNumber(robot.anomaly_score, 1)
                    }
                    hint={`Threshold ${robot.anomaly_threshold ?? "—"}`}
                    help="0–100 novelty score comparing the latest telemetry window with learned normal behavior. The threshold is the decision boundary; this is not a failure probability."
                    icon={Gauge}
                    className="border-slate-700 bg-surface-900"
                  />
                  <MetricCard
                    label="Risk"
                    value={
                      robot.maintenance_risk_score === null
                        ? "—"
                        : formatNumber(robot.maintenance_risk_score, 1)
                    }
                    hint="Prioritization score"
                    help="Weighted 0–100 maintenance prioritization score. Higher means inspect sooner; it is not remaining useful life."
                    icon={CircleDot}
                    className="border-slate-700 bg-surface-900"
                  />
                </div>

                <dl className="mt-4 divide-y divide-slate-800/70 text-xs">
                  <div className="flex justify-between gap-4 py-2">
                    <dt className="text-slate-500">Scenario</dt>
                    <dd className="text-right text-slate-300">{robot.profile}</dd>
                  </div>
                  <div className="flex justify-between gap-4 py-2">
                    <dt className="text-slate-500">Connection</dt>
                    <dd className="flex items-center gap-1.5 text-slate-300">
                      {robot.connection_ok ? (
                        <Wifi className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
                      ) : (
                        <WifiOff className="h-3.5 w-3.5 text-rose-400" aria-hidden="true" />
                      )}
                      {robot.connection_ok ? "Connected" : "Disconnected"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4 py-2">
                    <dt className="text-slate-500">Data quality</dt>
                    <dd className="capitalize text-slate-300">
                      {robot.latest_telemetry?.data_quality ?? "—"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4 py-2">
                    <dt className="text-slate-500">Active alerts</dt>
                    <dd>
                      <Link to="/alerts" className="inline-flex items-center gap-1 text-cyan-300">
                        <Bell className="h-3.5 w-3.5" aria-hidden="true" />
                        {robot.active_alerts}
                      </Link>
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4 py-2">
                    <dt className="text-slate-500">Last assessment</dt>
                    <dd className="font-mono text-[10px] text-slate-400">
                      {formatUtc(robot.last_assessment_at)}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4 py-2">
                    <dt className="text-slate-500">Baseline temperature</dt>
                    <dd className="font-mono text-slate-300">
                      {formatNumber(robot.baseline?.temperature_mean_c, 1)} °C
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4 py-2">
                    <dt className="text-slate-500">Tool configuration</dt>
                    <dd className="text-right text-slate-300">
                      {robot.baseline?.tool_id ?? "none"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4 py-2">
                    <dt className="text-slate-500">Baseline source</dt>
                    <dd className="text-right text-slate-300">
                      {robot.baseline?.baseline_source ?? "—"}
                    </dd>
                  </div>
                </dl>
              </Panel>

              <Notice tone="info" title="Scope">
                Live telemetry visualization only. No motor commands. The URDF preview is not a
                safety-certified digital twin.
              </Notice>
            </div>
          </div>

          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
            <Panel
              title="Joint envelope"
              subtitle={robot.joint_limits_note}
              contentClassName="p-0"
            >
              <div className="overflow-x-auto">
                <table className="table-base">
                  <thead>
                    <tr>
                      <th scope="col">Joint</th>
                      <th scope="col">Angle</th>
                      <th scope="col">Velocity</th>
                      <th scope="col">Position in envelope</th>
                    </tr>
                  </thead>
                  <tbody>
                    {robot.joint_limits.map((limit, index) => {
                      const key = `j${index + 1}`;
                      const angle = valueFor(robot.latest_telemetry, key);
                      const velocity = valueFor(robot.latest_telemetry, `v${index + 1}`);
                      const position =
                        angle === null || angle === undefined
                          ? null
                          : ((angle - limit.min) / (limit.max - limit.min)) * 100;
                      return (
                        <tr key={limit.joint}>
                          <th
                            scope="row"
                            className="px-4 py-2.5 text-left font-mono text-xs text-slate-300"
                          >
                            {limit.joint}
                          </th>
                          <td className="font-mono text-xs tabular-nums">
                            {formatNumber(angle, 1)}°
                          </td>
                          <td className="font-mono text-xs tabular-nums text-slate-400">
                            {formatNumber(velocity, 1)} °/s
                          </td>
                          <td className="min-w-36">
                            <ProgressBar
                              value={position}
                              barClassName="bg-cyan-400/80"
                              className="h-1"
                              label={`${limit.joint} position within configured joint envelope`}
                            />
                            <div className="mt-1 font-mono text-[9px] text-slate-600">
                              {formatNumber(limit.min, 0)}° … {formatNumber(limit.max, 0)}°
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Panel>

            <Panel
              title="Angle history"
              subtitle={
                telemetry.data
                  ? `${telemetry.data.range_label} · ${telemetry.data.bucket_seconds}s buckets · ${telemetry.data.sample_count.toLocaleString("en-GB")} samples`
                  : "Loading 15-minute telemetry…"
              }
              action={
                telemetry.error ? (
                  <button type="button" className="btn btn-ghost btn-sm" onClick={telemetry.refresh}>
                    Retry
                  </button>
                ) : (
                  <span className="text-[10px] text-slate-500">UTC</span>
                )
              }
            >
              {telemetry.error && !telemetry.data ? (
                <ErrorState error={telemetry.error} onRetry={telemetry.refresh} compact />
              ) : telemetry.data ? (
                <SeriesChart
                  data={telemetryChartData(telemetry.data.points, JOINT_SERIES)}
                  series={JOINT_SERIES}
                  unit="deg"
                  height={280}
                />
              ) : (
                <LoadingPanel rows={6} label="Loading joint history" />
              )}
            </Panel>
          </div>

          <RecentTelemetryPanel robot={robot} telemetry={telemetry} />
        </>
      ) : null}
    </div>
  );
}

function RecentTelemetryPanel({
  robot,
  telemetry,
}: {
  robot: RobotDetail;
  telemetry: {
    data: TelemetryResponse | null;
    error: Error | null;
    refresh: () => void;
  };
}) {
  const rows = telemetry.data ? telemetry.data.points.slice(-8).reverse() : [];
  const latest = robot.latest_telemetry;

  return (
    <Panel
      title="Recent samples"
      subtitle={
        latest
          ? `Latest sample ${formatUtc(latest.timestamp)} · bucketed view below uses ${telemetry.data?.bucket_seconds ?? "—"}s intervals`
          : "No telemetry received yet."
      }
      action={
        <span className="inline-flex items-center gap-1.5 text-[10px] text-slate-500">
          <Thermometer className="h-3.5 w-3.5" aria-hidden="true" />
          {robot.data_source}
        </span>
      }
      contentClassName="p-0"
    >
      {telemetry.error && !telemetry.data ? (
        <div className="p-4">
          <ErrorState error={telemetry.error} onRetry={telemetry.refresh} compact />
        </div>
      ) : rows.length === 0 ? (
        <div className="p-4">
          <EmptyState
            title="No recent telemetry"
            message="No telemetry sample has been received in this range yet."
          />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="table-base">
            <caption className="sr-only">Recent bucketed telemetry for {robot.robot_id}</caption>
            <thead>
              <tr>
                <th scope="col">Time (UTC)</th>
                <th scope="col">Temp</th>
                <th scope="col">Current</th>
                <th scope="col">Vibration</th>
                <th scope="col">Tracking error</th>
                <th scope="col">Latency</th>
                <th scope="col">Connection</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.timestamp}>
                  <td className="whitespace-nowrap font-mono text-[11px] text-slate-400">
                    {formatUtcTime(row.timestamp)}
                    <span className="ml-1 text-slate-600">{formatRelative(row.timestamp)}</span>
                  </td>
                  <td className="font-mono tabular-nums">
                    {formatNumber(row.temperature_c, 1)} °C
                  </td>
                  <td className="font-mono tabular-nums">
                    {formatNumber(row.current_a, 2)} A
                  </td>
                  <td className="font-mono tabular-nums">
                    {formatNumber(row.vibration_mm_s, 2)} mm/s
                  </td>
                  <td className="font-mono tabular-nums">
                    {formatNumber(row.tracking_error_deg, 2)} °
                  </td>
                  <td className="font-mono tabular-nums">
                    {formatNumber(row.latency_ms, 0)} ms
                  </td>
                  <td>
                    <span
                      className={cn(
                        "inline-flex items-center gap-1.5 text-xs",
                        (row.connection_ok_ratio ?? 0) > 0.95
                          ? "text-emerald-300"
                          : "text-amber-300",
                      )}
                    >
                      <Link2 className="h-3 w-3" aria-hidden="true" />
                      {formatNumber((row.connection_ok_ratio ?? 0) * 100, 0)}%
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

export default function RobotTwinPage() {
  const [params, setParams] = useSearchParams();
  const robots = usePolling(() => api.robots(), 5000);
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

  const selectRobot = (robotId: string) => {
    setSelected(robotId);
    setParams({ robot: robotId }, { replace: true });
  };

  return (
    <div>
      <PageHeader
        eyebrow="Twin"
        title="Robot arm twin"
        description="One large kinematic twin for the selected arm. The model follows live joint telemetry and never commands the physical robot."
        actions={
          <RobotSelector
            robots={robots.data?.items ?? null}
            value={selected}
            onChange={selectRobot}
            id="twin-robot"
          />
        }
      />

      {robots.error && !robots.data ? (
        <ErrorState error={robots.error} onRetry={robots.refresh} />
      ) : null}

      <div className="mt-6">
        <TwinContent key={selected} robotId={selected} />
      </div>
    </div>
  );
}
