import { Link } from "react-router-dom";
import type { RobotSnapshot } from "@/types";
import {
  cn,
  formatNumber,
  formatRelative,
  formatUtc,
  healthTone,
} from "@/lib/format";
import { ProgressBar, RiskBadge, StatusBadge } from "@/components/ui";

export default function RobotCard({ robot }: { robot: RobotSnapshot }) {
  const health = healthTone(robot.health_score);

  return (
    <Link
      to={`/twin?robot=${encodeURIComponent(robot.robot_id)}`}
      aria-label={`Open digital twin for ${robot.robot_id}, ${robot.name}. ${robot.status}, ${robot.risk_category} risk.`}
      className="panel group block p-4 transition-colors hover:bg-slate-900/60"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-[10px] text-slate-500">{robot.robot_id}</span>
            <StatusBadge status={robot.status} />
          </div>
          <h3 className="mt-2 truncate text-[15px] font-bold tracking-[-0.02em] text-slate-100">
            {robot.name}
          </h3>
          <p className="mt-0.5 truncate text-[10px] text-slate-500">
            {robot.profile}
            {robot.mode ? ` · ${robot.mode}` : ""}
          </p>
          <p className="mt-0.5 truncate text-[9px] text-slate-600">{robot.model}</p>
        </div>
        <span
          aria-hidden="true"
          className="shrink-0 text-[14px] text-slate-500 transition-colors group-hover:text-cyan-300"
        >
          →
        </span>
      </div>

      <div className="mt-4 flex items-end justify-between gap-4">
        <div>
          <div className="mono-label">Health</div>
          <div className="mt-1 flex items-baseline gap-1">
            <span
              className={cn(
                "text-[32px] font-bold leading-none tracking-[-0.05em] tabular-nums",
                health.text,
              )}
            >
              {robot.health_score === null ? "—" : formatNumber(robot.health_score, 0)}
            </span>
            <span className="text-[9px] text-slate-500">/100</span>
          </div>
        </div>
        <RiskBadge category={robot.risk_category} />
      </div>

      <ProgressBar
        value={robot.health_score}
        barClassName={health.bar}
        className="mt-3"
        label={`${robot.robot_id} health score`}
      />

      <dl className="mt-3 grid grid-cols-3 gap-2 border-t border-slate-800 pt-3">
        <div>
          <dt className="mono-label">Anomaly</dt>
          <dd className="mt-1 font-mono text-[12px] tabular-nums text-slate-200">
            {robot.anomaly_score === null ? "—" : formatNumber(robot.anomaly_score, 1)}
          </dd>
        </div>
        <div>
          <dt className="mono-label">Risk</dt>
          <dd className="mt-1 font-mono text-[12px] tabular-nums text-slate-200">
            {robot.maintenance_risk_score === null
              ? "—"
              : formatNumber(robot.maintenance_risk_score, 1)}
          </dd>
        </div>
        <div>
          <dt className="mono-label">Alerts</dt>
          <dd
            className={cn(
              "mt-1 font-mono text-[12px] tabular-nums",
              robot.active_alerts > 0 ? "text-rose-300" : "text-slate-200",
            )}
          >
            {robot.active_alerts}
          </dd>
        </div>
      </dl>

      <div className="mt-3 flex items-center justify-between gap-2 text-[9px] text-slate-500">
        <span title={formatUtc(robot.last_telemetry_at)}>
          Telemetry {formatRelative(robot.last_telemetry_at)}
        </span>
        {robot.latest_synthetic_label ? (
          <span className="border border-amber-500/30 px-1.5 py-0.5 text-[8px] uppercase tracking-[0.08em] text-amber-300">
            {robot.latest_synthetic_label}
          </span>
        ) : null}
      </div>
    </Link>
  );
}
