import { AlertTriangle, Bell, Check, CheckCheck, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import {
  EmptyState,
  ErrorState,
  LoadingPanel,
  Notice,
  PageHeader,
  Panel,
} from "@/components/ui";
import { usePolling } from "@/hooks/usePolling";
import {
  alertStatusClasses,
  cn,
  formatRelative,
  formatUtc,
  severityClasses,
} from "@/lib/format";
import type { Alert, RobotSnapshot } from "@/types";

const PAGE_SIZE = 25;

interface Filters {
  robot_id: string;
  severity: string;
  status: string;
}

function AlertFilterBar({
  filters,
  onChange,
  robots,
}: {
  filters: Filters;
  onChange: (filters: Filters) => void;
  robots: RobotSnapshot[];
}) {
  const update = (key: keyof Filters, value: string) => onChange({ ...filters, [key]: value });
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <div>
        <label htmlFor="alert-robot-filter" className="label">
          Robot
        </label>
        <select
          id="alert-robot-filter"
          className="select"
          value={filters.robot_id}
          onChange={(event) => update("robot_id", event.target.value)}
        >
          <option value="">All robots</option>
          {robots.map((robot) => (
            <option key={robot.robot_id} value={robot.robot_id}>
              {robot.name === robot.robot_id ? robot.robot_id : `${robot.robot_id} · ${robot.name}`}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label htmlFor="alert-severity-filter" className="label">
          Severity
        </label>
        <select
          id="alert-severity-filter"
          className="select"
          value={filters.severity}
          onChange={(event) => update("severity", event.target.value)}
        >
          <option value="">All severities</option>
          <option value="critical">Critical</option>
          <option value="warning">Warning</option>
          <option value="info">Info</option>
        </select>
      </div>
      <div>
        <label htmlFor="alert-status-filter" className="label">
          Status
        </label>
        <select
          id="alert-status-filter"
          className="select"
          value={filters.status}
          onChange={(event) => update("status", event.target.value)}
        >
          <option value="">All statuses</option>
          <option value="open">Open</option>
          <option value="acknowledged">Acknowledged</option>
          <option value="resolved">Resolved</option>
        </select>
      </div>
      <div className="flex items-end">
        <button
          type="button"
          className="btn btn-ghost"
          onClick={() => onChange({ robot_id: "", severity: "", status: "" })}
          disabled={!filters.robot_id && !filters.severity && !filters.status}
        >
          Clear filters
        </button>
      </div>
    </div>
  );
}

function AlertsView({
  filters,
  page,
  onPageChange,
  robots,
  onFiltersChange,
}: {
  filters: Filters;
  page: number;
  onPageChange: (page: number) => void;
  robots: RobotSnapshot[];
  onFiltersChange: (filters: Filters) => void;
}) {
  const offset = page * PAGE_SIZE;
  const { data, error, loading, refreshing, refresh } = usePolling(
    () =>
      api.alerts({
        robot_id: filters.robot_id || undefined,
        severity: filters.severity || undefined,
        status: filters.status || undefined,
        limit: PAGE_SIZE,
        offset,
      }),
    10000,
  );
  const [actionId, setActionId] = useState<number | null>(null);
  const [actionError, setActionError] = useState<Error | null>(null);

  const act = async (alert: Alert, action: "acknowledge" | "resolve") => {
    setActionId(alert.id);
    setActionError(null);
    try {
      if (action === "acknowledge") {
        await api.acknowledgeAlert(alert.id);
      } else {
        await api.resolveAlert(alert.id);
      }
      refresh();
    } catch (caught) {
      setActionError(caught instanceof Error ? caught : new Error("Action failed"));
    } finally {
      setActionId(null);
    }
  };

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-4">
      <Panel
        title="Filters"
        subtitle="Filters apply to the alert log, including seeded synthetic history."
      >
        <AlertFilterBar filters={filters} onChange={onFiltersChange} robots={robots} />
      </Panel>

      {actionError ? (
        <Notice tone="danger" title="Action failed" icon={AlertTriangle}>
          {actionError.message}
        </Notice>
      ) : null}

      {error && !data ? <ErrorState error={error} onRetry={refresh} /> : null}
      {error && data ? <ErrorState error={error} onRetry={refresh} compact /> : null}

      <Panel
        title="Alert log"
        subtitle={
          data
            ? `${total} alert${total === 1 ? "" : "s"} ${total === 1 ? "matches" : "match"} the current filters`
            : "Loading alerts…"
        }
        action={
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={refresh}
            disabled={refreshing}
          >
            <RefreshCw
              className={cn("h-3.5 w-3.5", refreshing && "animate-spin")}
              aria-hidden="true"
            />
            Refresh
          </button>
        }
        contentClassName="p-0"
      >
        {loading && !data ? (
          <div className="p-4">
            <LoadingPanel rows={7} label="Loading alerts" />
          </div>
        ) : items.length === 0 ? (
          <div className="p-4">
            <EmptyState
              title="No alerts match"
              message="Try clearing filters or wait for the simulator to generate the next assessment."
              icon={Bell}
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="table-base min-w-[900px]">
              <thead>
                <tr>
                  <th scope="col">Severity</th>
                  <th scope="col">Robot</th>
                  <th scope="col">Alert</th>
                  <th scope="col">Triggered (UTC)</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="text-right">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody>
                {items.map((alert) => (
                  <tr key={alert.id}>
                    <td>
                      <span
                        className={cn(
                          "inline-flex rounded-full border px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.1em]",
                          severityClasses(alert.severity),
                        )}
                      >
                        {alert.severity}
                      </span>
                    </td>
                    <td className="whitespace-nowrap">
                      <Link
                        to={`/twin?robot=${encodeURIComponent(alert.robot_id)}`}
                        className="font-mono text-xs text-cyan-300 hover:text-cyan-200"
                      >
                        {alert.robot_id}
                      </Link>
                    </td>
                    <td className="max-w-md">
                      <div className="text-xs font-medium text-slate-200">{alert.title}</div>
                      <p className="mt-0.5 text-[11px] leading-relaxed text-slate-500">
                        {alert.message}
                      </p>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-[9px] text-slate-600">
                        <span className="font-mono uppercase tracking-wide">{alert.source}</span>
                        {alert.note ? <span>Note: {alert.note}</span> : null}
                      </div>
                    </td>
                    <td className="whitespace-nowrap font-mono text-[11px] text-slate-400">
                      <div title={formatUtc(alert.triggered_at)}>
                        {formatRelative(alert.triggered_at)}
                      </div>
                      <div className="mt-0.5 text-[9px] text-slate-600">
                        {formatUtc(alert.triggered_at)}
                      </div>
                    </td>
                    <td>
                      <span
                        className={cn(
                          "inline-flex rounded-full border px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.08em]",
                          alertStatusClasses(alert.status),
                        )}
                      >
                        {alert.status}
                      </span>
                      {alert.resolved_at ? (
                        <div className="mt-1 text-[9px] text-slate-600">
                          {formatRelative(alert.resolved_at)}
                        </div>
                      ) : null}
                    </td>
                    <td>
                      <div className="flex justify-end gap-1.5">
                        {alert.status === "open" ? (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => void act(alert, "acknowledge")}
                            disabled={actionId === alert.id}
                            aria-label={`Acknowledge alert ${alert.id}`}
                          >
                            <Check className="h-3 w-3" aria-hidden="true" />
                            Acknowledge
                          </button>
                        ) : null}
                        {alert.status !== "resolved" ? (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => void act(alert, "resolve")}
                            disabled={actionId === alert.id}
                            aria-label={`Resolve alert ${alert.id}`}
                          >
                            <CheckCheck className="h-3 w-3" aria-hidden="true" />
                            Resolve
                          </button>
                        ) : (
                          <span className="text-[10px] text-slate-600">No action</span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/80 px-4 py-3">
          <span className="text-[10px] text-slate-500">
            Page {page + 1} of {pageCount} · {PAGE_SIZE} per page
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => onPageChange(page - 1)}
              disabled={page <= 0 || loading}
            >
              Previous
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => onPageChange(page + 1)}
              disabled={page + 1 >= pageCount || loading}
            >
              Next
            </button>
          </div>
        </div>
      </Panel>

      <Notice tone="info" title="About this alert log">
        Alerts are produced by the simulation and assessment engine. Historical seeded alerts are
        synthetic examples; scenario labels describe injected behavior, not observed hardware
        faults. Acknowledging or resolving an alert changes only the app database.
      </Notice>
    </div>
  );
}

export default function AlertsPage() {
  const [params] = useSearchParams();
  const [filters, setFilters] = useState<Filters>({
    robot_id: params.get("robot") ?? "",
    severity: "",
    status: "",
  });
  const [page, setPage] = useState(0);
  const robots = usePolling(() => api.robots(), 30000);

  const filterKey = `${filters.robot_id}|${filters.severity}|${filters.status}|${page}`;

  return (
    <div>
      <PageHeader
        eyebrow="Alerts"
        title="Alert log and response"
        description="Review anomaly, communication and data-gap alerts across the simulated fleet. Acknowledge or resolve events without affecting telemetry."
      />

      {robots.error && !robots.data ? (
        <ErrorState error={robots.error} onRetry={robots.refresh} compact />
      ) : null}

      <AlertsView
        key={filterKey}
        filters={filters}
        page={page}
        onPageChange={setPage}
        robots={robots.data?.items ?? []}
        onFiltersChange={(next) => {
          setPage(0);
          setFilters(next);
        }}
      />
    </div>
  );
}
