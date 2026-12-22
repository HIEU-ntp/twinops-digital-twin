import { RefreshCw, SlidersHorizontal } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import Pipeline, { type PipelineStage } from "@/components/Pipeline";
import RobotCard from "@/components/RobotCard";
import {
  EmptyState,
  ErrorState,
  LoadingCards,
  PageHeader,
  Panel,
} from "@/components/ui";
import { usePolling } from "@/hooks/usePolling";
import { cn, formatNumber, formatUtc } from "@/lib/format";

function FleetStat({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: string;
  hint: string;
  tone?: string;
}) {
  return (
    <div className="border-b border-r border-slate-700 p-3">
      <div className="mono-label">{label}</div>
      <div className={cn("mt-1 text-[24px] font-bold leading-none tabular-nums", tone ?? "text-slate-100")}>
        {value}
      </div>
      <div className="mt-1 text-[9px] leading-relaxed text-slate-500">{hint}</div>
    </div>
  );
}

export default function OverviewPage() {
  const { data, error, loading, refreshing, refresh } = usePolling(() => api.robots(), 5000);
  const robots = data?.items ?? [];

  const online = robots.filter((robot) => robot.status === "Online").length;
  const alerts = robots.reduce((sum, robot) => sum + robot.active_alerts, 0);
  const attention = robots.filter(
    (robot) =>
      !robot.online ||
      robot.risk_category === "Medium" ||
      robot.risk_category === "High" ||
      robot.active_alerts > 0,
  ).length;
  const scored = robots.filter((robot) => robot.health_score !== null);
  const averageHealth =
    scored.length > 0
      ? scored.reduce((sum, robot) => sum + (robot.health_score ?? 0), 0) / scored.length
      : null;
  const flagged = robots.filter(
    (robot) =>
      robot.anomaly_score !== null &&
      robot.anomaly_threshold !== null &&
      robot.anomaly_score >= robot.anomaly_threshold,
  ).length;
  const highRisk = robots.filter((robot) => robot.risk_category === "High").length;
  const external = robots.filter((robot) => robot.data_source === "external").length;
  const offline = robots.filter((robot) => robot.status === "Offline").length;

  const stages: PipelineStage[] = [
    {
      id: "ingest",
      label: "Ingest",
      value: loading && !data ? "—" : `${robots.length}`,
      detail: `${online} online · ${external} external`,
      tone: offline > 0 ? "warn" : "good",
    },
    {
      id: "normalize",
      label: "Normalize",
      value: loading && !data ? "—" : `${scored.length}/${robots.length}`,
      detail: "feature windows",
      tone: scored.length === robots.length ? "good" : "warn",
    },
    {
      id: "anomaly",
      label: "Anomaly",
      value: loading && !data ? "—" : `${flagged}`,
      detail: "above threshold",
      tone: flagged > 0 ? "bad" : "good",
    },
    {
      id: "risk",
      label: "Risk",
      value: loading && !data ? "—" : `${highRisk} high`,
      detail: `${attention} need attention`,
      tone: highRisk > 0 ? "bad" : attention > 0 ? "warn" : "good",
    },
    {
      id: "maintenance",
      label: "Maintenance",
      value: loading && !data ? "—" : `${alerts}`,
      detail: "open alerts",
      tone: alerts > 0 ? "warn" : "good",
    },
    {
      id: "explain",
      label: "Explain AI",
      value: loading && !data ? "—" : `${scored.length}`,
      detail: "ablation + weights",
      tone: "accent",
    },
  ];

  return (
    <div>
      <PageHeader
        eyebrow="Fleet overview"
        title="Three-robot operations console"
        description="One signal path from robot telemetry to anomaly detection, maintenance risk and an explainable inspection decision. Times are UTC."
        actions={
          <>
            <button type="button" className="btn btn-ghost" onClick={refresh} disabled={refreshing}>
              <RefreshCw
                className={cn("h-3.5 w-3.5", refreshing && "animate-spin")}
                aria-hidden="true"
              />
              Refresh
            </button>
            <Link to="/simulation" className="btn btn-primary">
              <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
              Simulation
            </Link>
          </>
        }
      />

      {error && !data ? <ErrorState error={error} onRetry={refresh} /> : null}
      {error && data ? (
        <div className="mb-4">
          <ErrorState error={error} onRetry={refresh} compact />
        </div>
      ) : null}

      <section className="border border-slate-100 bg-slate-100 p-4 text-surface-950 sm:p-5">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-2 border-b border-white/15 pb-2">
          <div>
            <div className="text-[9px] uppercase tracking-[0.18em] text-white/45">[live] signal path</div>
            <div className="mt-1 text-[12px] font-bold uppercase tracking-[0.12em]">
              telemetry → normalize → anomaly → risk → maintenance → explain
            </div>
          </div>
          <div className="font-mono text-[9px] text-white/45">
            {data ? `snapshot ${formatUtc(data.generated_at)}` : "waiting for snapshot"}
          </div>
        </div>
        <Pipeline stages={stages} dark />
        <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[9px] text-white/45">
          <span>[raw] robot samples</span>
          <span>[canonical] seven features</span>
          <span>[novelty] isolation forest</span>
          <span>[priority] weighted risk</span>
          <span>[action] inspection list</span>
          <span>[reason] model ablation</span>
        </div>
      </section>

      <div className="mt-4 grid grid-cols-2 border-l border-t border-slate-700 sm:grid-cols-3 lg:grid-cols-5">
        <FleetStat
          label="Fleet"
          value={loading && !data ? "—" : `${robots.length}`}
          hint="2 QA arms + 1 mobile cell"
        />
        <FleetStat
          label="Online"
          value={loading && !data ? "—" : `${online}`}
          hint={offline > 0 ? `${offline} offline` : "all reporting"}
          tone="text-emerald-300"
        />
        <FleetStat
          label="Needs attention"
          value={loading && !data ? "—" : `${attention}`}
          hint="risk or alerts"
          tone={attention > 0 ? "text-amber-300" : "text-slate-100"}
        />
        <FleetStat
          label="Active alerts"
          value={loading && !data ? "—" : `${alerts}`}
          hint="open + acknowledged"
          tone={alerts > 0 ? "text-rose-300" : "text-slate-100"}
        />
        <FleetStat
          label="Average health"
          value={
            (loading && !data) || averageHealth === null
              ? "—"
              : `${formatNumber(averageHealth, 0)}`
          }
          hint="0–100 composite"
          tone="text-cyan-300"
        />
      </div>

      <div className="mt-6">
        <Panel
          title="Fleet register"
          subtitle={
            data
              ? `${robots.length} robots · generated ${formatUtc(data.generated_at)} · poll 5s`
              : "Loading fleet snapshot…"
          }
          action={
            <span className="flex items-center gap-1.5 text-[9px] uppercase tracking-[0.1em] text-slate-500">
              <span
                className={cn("h-1 w-1", refreshing ? "animate-pulse bg-cyan-400" : "bg-emerald-400")}
              />
              {refreshing ? "updating" : "live"}
            </span>
          }
          contentClassName="p-3"
        >
          {loading && !data ? (
            <LoadingCards />
          ) : robots.length === 0 ? (
            <EmptyState
              title="No robots registered"
              message="The fleet snapshot is empty. Restart the backend to seed the robot profiles."
            />
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              {robots.map((robot) => (
                <RobotCard key={robot.robot_id} robot={robot} />
              ))}
            </div>
          )}
        </Panel>
      </div>

      <div className="mt-6 grid gap-4 md:grid-cols-3">
        <Panel title="Anomaly">
          <p className="text-[10px] leading-relaxed text-slate-400">
            A 0–100 novelty score: how far the latest window differs from learned normal behavior.
            It answers <span className="text-slate-200">“is this unusual?”</span>, not “will it fail?”.
          </p>
        </Panel>
        <Panel title="Maintenance risk">
          <p className="text-[10px] leading-relaxed text-slate-400">
            A weighted 0–100 priority score from anomaly frequency, temperature, vibration,
            current, tracking, communication and data gaps. It answers{" "}
            <span className="text-slate-200">“inspect which robot first?”</span>.
          </p>
        </Panel>
        <Panel title="Health">
          <p className="text-[10px] leading-relaxed text-slate-400">
            A 0–100 composite summary of risk, novelty, communication and data coverage. Higher is
            healthier. Use it as a fleet-level signal, not a certified diagnosis.
          </p>
        </Panel>
      </div>
    </div>
  );
}
