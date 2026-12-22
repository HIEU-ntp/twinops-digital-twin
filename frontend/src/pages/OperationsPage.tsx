import { AlertTriangle, Check, CheckCheck, Plus, RefreshCw } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import {
  EmptyState,
  ErrorState,
  LoadingPanel,
  Notice,
  PageHeader,
  Panel,
  SectionHeading,
} from "@/components/ui";
import { usePolling } from "@/hooks/usePolling";
import {
  alertStatusClasses,
  cn,
  formatRelative,
  formatUtc,
  severityClasses,
} from "@/lib/format";
import type { Alert, MaintenanceCreate, RobotSnapshot } from "@/types";

const EVENT_TYPES: Array<{ value: MaintenanceCreate["event_type"]; label: string }> = [
  { value: "inspection", label: "Inspection" },
  { value: "preventive", label: "Preventive" },
  { value: "corrective", label: "Corrective repair" },
  { value: "calibration", label: "Calibration" },
  { value: "part_replacement", label: "Part replacement" },
];

function localDatetimeValue(date: Date): string {
  const offset = date.getTimezoneOffset() * 60_000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 16);
}

function ScopeSelect({
  robots,
  value,
  onChange,
}: {
  robots: RobotSnapshot[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <div>
      <label htmlFor="operations-scope" className="label">
        Robot scope
      </label>
      <select
        id="operations-scope"
        className="select min-w-52"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">All robots</option>
        {robots.map((robot) => (
          <option key={robot.robot_id} value={robot.robot_id}>
            {robot.robot_id} · {robot.status}
          </option>
        ))}
      </select>
    </div>
  );
}

function AlertRow({
  alert,
  busy,
  onAct,
}: {
  alert: Alert;
  busy: boolean;
  onAct: (alert: Alert, action: "acknowledge" | "resolve") => void;
}) {
  return (
    <tr>
      <td>
        <span
          className={cn(
            "inline-flex border px-1.5 py-0.5 text-[8px] font-semibold uppercase tracking-[0.08em]",
            severityClasses(alert.severity),
          )}
        >
          {alert.severity}
        </span>
      </td>
      <td className="whitespace-nowrap font-mono text-[10px] text-slate-400">{alert.robot_id}</td>
      <td className="max-w-md">
        <div className="text-[10px] font-medium text-slate-200">{alert.title}</div>
        <div className="mt-0.5 line-clamp-2 text-[9px] leading-relaxed text-slate-500">
          {alert.message}
        </div>
      </td>
      <td className="whitespace-nowrap">
        <span
          className={cn(
            "inline-flex border px-1.5 py-0.5 text-[8px] font-semibold uppercase tracking-[0.08em]",
            alertStatusClasses(alert.status),
          )}
        >
          {alert.status}
        </span>
        <div className="mt-1 font-mono text-[8px] text-slate-500">
          {formatRelative(alert.triggered_at)}
        </div>
      </td>
      <td>
        <div className="flex justify-end gap-1">
          {alert.status === "open" ? (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => onAct(alert, "acknowledge")}
              disabled={busy}
              aria-label={`Acknowledge alert ${alert.id}`}
            >
              <Check className="h-3 w-3" aria-hidden="true" />
            </button>
          ) : null}
          {alert.status !== "resolved" ? (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => onAct(alert, "resolve")}
              disabled={busy}
              aria-label={`Resolve alert ${alert.id}`}
            >
              <CheckCheck className="h-3 w-3" aria-hidden="true" />
            </button>
          ) : (
            <span className="text-[8px] text-slate-500">—</span>
          )}
        </div>
      </td>
    </tr>
  );
}

function AlertsSection({ robotId, onScopeRobot }: { robotId: string; onScopeRobot: (id: string) => void }) {
  const alerts = usePolling(
    () =>
      api.alerts({
        robot_id: robotId || undefined,
        limit: 10,
        offset: 0,
      }),
    10000,
  );
  const [busyId, setBusyId] = useState<number | null>(null);
  const [actionError, setActionError] = useState<Error | null>(null);

  const act = async (alert: Alert, action: "acknowledge" | "resolve") => {
    setBusyId(alert.id);
    setActionError(null);
    try {
      if (action === "acknowledge") await api.acknowledgeAlert(alert.id);
      else await api.resolveAlert(alert.id);
      alerts.refresh();
    } catch (caught) {
      setActionError(caught instanceof Error ? caught : new Error("Action failed"));
    } finally {
      setBusyId(null);
    }
  };

  const items = alerts.data?.items ?? [];

  return (
    <Panel
      title="Alert queue"
      subtitle={
        alerts.data
          ? `${alerts.data.total} ${alerts.data.total === 1 ? "alert" : "alerts"} in scope`
          : "Loading alerts…"
      }
      action={
        <button type="button" className="btn btn-ghost btn-sm" onClick={alerts.refresh}>
          <RefreshCw
            className={cn("h-3 w-3", alerts.refreshing && "animate-spin")}
            aria-hidden="true"
          />
          Refresh
        </button>
      }
      contentClassName="p-0"
    >
      {actionError ? (
        <div className="p-3">
          <ErrorState error={actionError} compact />
        </div>
      ) : null}
      {alerts.error && !alerts.data ? (
        <div className="p-3">
          <ErrorState error={alerts.error} onRetry={alerts.refresh} compact />
        </div>
      ) : alerts.loading && !alerts.data ? (
        <div className="p-3">
          <LoadingPanel rows={5} label="Loading alerts" />
        </div>
      ) : items.length === 0 ? (
        <div className="p-3">
          <EmptyState
            title="No alerts"
            message="No alert matches this robot scope. The assessment engine creates alerts when thresholds are crossed."
          />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="table-base min-w-[680px]">
            <thead>
              <tr>
                <th scope="col">Sev</th>
                <th scope="col">Robot</th>
                <th scope="col">Alert</th>
                <th scope="col">Status</th>
                <th scope="col" className="text-right">
                  Act
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((alert) => (
                <AlertRow key={alert.id} alert={alert} busy={busyId === alert.id} onAct={act} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="border-t border-slate-800 px-3 py-2">
        <Link
          to={robotId ? `/twin?robot=${encodeURIComponent(robotId)}` : "/twin"}
          className="link text-[9px]"
          onClick={() => {
            if (!robotId && items[0]) onScopeRobot(items[0].robot_id);
          }}
        >
          [inspect robot state]
        </Link>
      </div>
    </Panel>
  );
}

function MaintenanceSection({ robots, robotId }: { robots: RobotSnapshot[]; robotId: string }) {
  const history = usePolling(
    () =>
      api.maintenance({
        robot_id: robotId || undefined,
        limit: 8,
        offset: 0,
      }),
    30000,
  );
  const defaultRobot = robotId || robots[0]?.robot_id || "Robot-01";
  const [formRobot, setFormRobot] = useState(defaultRobot);
  const [eventType, setEventType] = useState<MaintenanceCreate["event_type"]>("inspection");
  const [title, setTitle] = useState("");
  const [technician, setTechnician] = useState("");
  const [notes, setNotes] = useState("");
  const [performedAt, setPerformedAt] = useState(() => localDatetimeValue(new Date()));
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [flash, setFlash] = useState<string | null>(null);

  useEffect(() => {
    setFormRobot(defaultRobot);
  }, [defaultRobot]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setFlash(null);
    if (!title.trim()) {
      setError(new Error("A short title is required."));
      return;
    }
    const performed = new Date(performedAt);
    if (Number.isNaN(performed.getTime())) {
      setError(new Error("Performed-at time is invalid."));
      return;
    }
    setSubmitting(true);
    try {
      await api.createMaintenance({
        robot_id: formRobot,
        event_type: eventType,
        title: title.trim(),
        technician: technician.trim() || null,
        notes: notes.trim(),
        performed_at: performed.toISOString(),
      });
      setFlash(`Maintenance record saved for ${formRobot}.`);
      setTitle("");
      setNotes("");
      setTechnician("");
      history.refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught : new Error("Could not save record."));
    } finally {
      setSubmitting(false);
    }
  };

  const items = history.data?.items ?? [];

  return (
    <Panel
      title="Maintenance ledger"
      subtitle={
        history.data
          ? `${history.data.total} ${history.data.total === 1 ? "record" : "records"} in scope`
          : "Loading maintenance history…"
      }
      action={
        <button type="button" className="btn btn-ghost btn-sm" onClick={history.refresh}>
          <RefreshCw
            className={cn("h-3 w-3", history.refreshing && "animate-spin")}
            aria-hidden="true"
          />
          Refresh
        </button>
      }
      contentClassName="p-0"
    >
      {history.error && !history.data ? (
        <div className="p-3">
          <ErrorState error={history.error} onRetry={history.refresh} compact />
        </div>
      ) : history.loading && !history.data ? (
        <div className="p-3">
          <LoadingPanel rows={4} label="Loading maintenance" />
        </div>
      ) : items.length === 0 ? (
        <div className="p-3">
          <EmptyState
            title="No maintenance records"
            message="Log the first inspection below. Entries are an operational history and do not change live risk scores."
          />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="table-base min-w-[560px]">
            <thead>
              <tr>
                <th scope="col">Event</th>
                <th scope="col">Robot</th>
                <th scope="col">Performed</th>
                <th scope="col">Technician</th>
              </tr>
            </thead>
            <tbody>
              {items.map((event) => (
                <tr key={event.id}>
                  <td className="max-w-xs">
                    <div className="text-[10px] font-medium text-slate-200">{event.title}</div>
                    <div className="mt-0.5 text-[8px] uppercase tracking-[0.08em] text-cyan-300">
                      {event.event_type.replaceAll("_", " ")} · #{event.id}
                    </div>
                  </td>
                  <td className="whitespace-nowrap font-mono text-[10px] text-slate-400">
                    {event.robot_id}
                  </td>
                  <td className="whitespace-nowrap font-mono text-[9px] text-slate-400">
                    {formatUtc(event.performed_at)}
                    <div className="text-[8px] text-slate-500">
                      recorded {formatRelative(event.created_at)}
                    </div>
                  </td>
                  <td className="text-[10px] text-slate-400">{event.technician || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <details className="border-t border-slate-700">
        <summary className="cursor-pointer list-none px-3 py-2 text-[9px] font-medium uppercase tracking-[0.1em] text-slate-400 marker:hidden">
          [+] log maintenance
        </summary>
        <form className="space-y-2.5 border-t border-slate-800 p-3" onSubmit={(event) => void submit(event)}>
          <div className="grid gap-2 sm:grid-cols-2">
            <div>
              <label htmlFor="ops-maintenance-robot" className="label">
                Robot
              </label>
              <select
                id="ops-maintenance-robot"
                className="select"
                value={formRobot}
                onChange={(event) => setFormRobot(event.target.value)}
                required
              >
                {robots.length === 0 ? <option value="">No robots</option> : null}
                {robots.map((robot) => (
                  <option key={robot.robot_id} value={robot.robot_id}>
                    {robot.robot_id}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="ops-maintenance-type" className="label">
                Type
              </label>
              <select
                id="ops-maintenance-type"
                className="select"
                value={eventType}
                onChange={(event) =>
                  setEventType(event.target.value as MaintenanceCreate["event_type"])
                }
              >
                {EVENT_TYPES.map((type) => (
                  <option key={type.value} value={type.value}>
                    {type.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="ops-maintenance-title" className="label">
                Title
              </label>
              <input
                id="ops-maintenance-title"
                className="input"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                maxLength={160}
                placeholder="Inspect wrist backlash"
                required
              />
            </div>
            <div>
              <label htmlFor="ops-maintenance-technician" className="label">
                Technician
              </label>
              <input
                id="ops-maintenance-technician"
                className="input"
                value={technician}
                onChange={(event) => setTechnician(event.target.value)}
                maxLength={80}
                placeholder="Optional"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="ops-maintenance-performed" className="label">
                Performed at
              </label>
              <input
                id="ops-maintenance-performed"
                type="datetime-local"
                className="input"
                value={performedAt}
                onChange={(event) => setPerformedAt(event.target.value)}
                required
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="ops-maintenance-notes" className="label">
                Notes
              </label>
              <textarea
                id="ops-maintenance-notes"
                className="textarea min-h-20"
                value={notes}
                onChange={(event) => setNotes(event.target.value)}
                maxLength={4000}
                placeholder="Findings, parts, follow-up"
              />
            </div>
          </div>
          {error ? <ErrorState error={error} compact /> : null}
          {flash ? (
            <Notice tone="success" title="Saved">
              {flash}
            </Notice>
          ) : null}
          <button type="submit" className="btn btn-primary w-full" disabled={submitting || !formRobot}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            {submitting ? "Saving…" : "Add record"}
          </button>
        </form>
      </details>
    </Panel>
  );
}

export default function OperationsPage() {
  const [params, setParams] = useSearchParams();
  const robots = usePolling(() => api.robots(), 30000);
  const scope = params.get("robot") ?? "";
  const list = robots.data?.items ?? [];

  const setScope = (robotId: string) => {
    if (robotId) setParams({ robot: robotId }, { replace: true });
    else setParams({}, { replace: true });
  };

  return (
    <div>
      <PageHeader
        eyebrow="Operations"
        title="Alert queue and maintenance ledger"
        description="Move from a raised alert to a human action. Acknowledging or resolving an alert changes the app database only; maintenance entries do not alter telemetry or risk scores."
        actions={
          <ScopeSelect robots={list} value={scope} onChange={setScope} />
        }
      />

      {robots.error && !robots.data ? (
        <ErrorState error={robots.error} onRetry={robots.refresh} />
      ) : null}

      <div className="space-y-6">
        <section>
          <SectionHeading
            index="01"
            title="Attention"
            description="Open and acknowledged alerts, newest first. Use the buttons to acknowledge or resolve."
            action={
              <span className="flex items-center gap-1.5 text-[9px] text-slate-500">
                <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                assessment + communication + data gaps
              </span>
            }
          />
          <AlertsSection robotId={scope} onScopeRobot={setScope} />
        </section>

        <section>
          <SectionHeading
            index="02"
            title="Action log"
            description="Completed human interventions. This is an operational history, not a model input."
          />
          <MaintenanceSection robots={list} robotId={scope} />
        </section>
      </div>
    </div>
  );
}
