import { CheckCircle2, ClipboardList, Plus, RefreshCw, Wrench } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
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
  cn,
  formatRelative,
  formatUtc,
} from "@/lib/format";
import type {
  MaintenanceCreate,
  MaintenanceEvent,
  RobotSnapshot,
} from "@/types";

const PAGE_SIZE = 20;

const EVENT_TYPES: Array<{ value: MaintenanceCreate["event_type"]; label: string }> = [
  { value: "inspection", label: "Inspection" },
  { value: "preventive", label: "Preventive maintenance" },
  { value: "corrective", label: "Corrective repair" },
  { value: "calibration", label: "Calibration" },
  { value: "part_replacement", label: "Part replacement" },
];

function localDatetimeValue(date: Date): string {
  const offset = date.getTimezoneOffset() * 60_000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 16);
}

function NewMaintenanceForm({
  robots,
  defaultRobotId,
  onCreated,
}: {
  robots: RobotSnapshot[];
  defaultRobotId: string;
  onCreated: () => void;
}) {
  const [robotId, setRobotId] = useState(defaultRobotId);
  const [eventType, setEventType] = useState<MaintenanceCreate["event_type"]>("inspection");
  const [title, setTitle] = useState("");
  const [technician, setTechnician] = useState("");
  const [notes, setNotes] = useState("");
  const [performedAt, setPerformedAt] = useState(() => localDatetimeValue(new Date()));
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [created, setCreated] = useState<MaintenanceEvent | null>(null);

  useEffect(() => {
    if (robots.length > 0 && !robots.some((robot) => robot.robot_id === robotId)) {
      setRobotId(robots[0].robot_id);
    }
  }, [robots, robotId]);

  useEffect(() => {
    if (defaultRobotId) setRobotId(defaultRobotId);
  }, [defaultRobotId]);

  const robot = robots.find((item) => item.robot_id === robotId);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setCreated(null);
    setError(null);
    if (!title.trim()) {
      setError(new Error("A short title is required."));
      return;
    }
    if (!performedAt) {
      setError(new Error("Performed-at time is required."));
      return;
    }
    const date = new Date(performedAt);
    if (Number.isNaN(date.getTime())) {
      setError(new Error("Performed-at time is not a valid date."));
      return;
    }
    setSubmitting(true);
    try {
      const result = await api.createMaintenance({
        robot_id: robotId,
        event_type: eventType,
        title: title.trim(),
        technician: technician.trim() || null,
        notes: notes.trim(),
        performed_at: date.toISOString(),
      });
      setCreated(result);
      setTitle("");
      setNotes("");
      setTechnician("");
      onCreated();
    } catch (caught) {
      setError(caught instanceof Error ? caught : new Error("Could not create maintenance record."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Panel
      title="Log maintenance"
      subtitle="Record an inspection, repair or calibration. Entries are stored with the selected robot."
      className="h-fit"
    >
      <form className="space-y-3.5" onSubmit={(event) => void submit(event)}>
        <div>
          <label htmlFor="maintenance-robot" className="label">
            Robot
          </label>
          <select
            id="maintenance-robot"
            className="select"
            value={robotId}
            onChange={(event) => setRobotId(event.target.value)}
            required
          >
            {robots.length === 0 ? <option value="">No robots available</option> : null}
            {robots.map((item) => (
              <option key={item.robot_id} value={item.robot_id}>
                {item.name === item.robot_id ? item.robot_id : `${item.robot_id} · ${item.name}`}
              </option>
            ))}
          </select>
          {robot ? (
            <p className="mt-1 text-[10px] text-slate-500">
              {robot.profile} · current risk {robot.risk_category}
            </p>
          ) : null}
        </div>

        <div>
          <label htmlFor="maintenance-type" className="label">
            Event type
          </label>
          <select
            id="maintenance-type"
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
          <label htmlFor="maintenance-title" className="label">
            Title
          </label>
          <input
            id="maintenance-title"
            className="input"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            maxLength={160}
            placeholder="e.g. Inspect wrist joint backlash"
            required
          />
        </div>

        <div>
          <label htmlFor="maintenance-technician" className="label">
            Technician (optional)
          </label>
          <input
            id="maintenance-technician"
            className="input"
            value={technician}
            onChange={(event) => setTechnician(event.target.value)}
            maxLength={80}
            placeholder="Initials or name"
          />
        </div>

        <div>
          <label htmlFor="maintenance-performed" className="label">
            Performed at (local time)
          </label>
          <input
            id="maintenance-performed"
            type="datetime-local"
            className="input"
            value={performedAt}
            onChange={(event) => setPerformedAt(event.target.value)}
            required
          />
          <p className="mt-1 text-[10px] text-slate-500">
            Converted to UTC when stored:{" "}
            <span className="font-mono text-slate-400">
              {performedAt && !Number.isNaN(new Date(performedAt).getTime())
                ? formatUtc(new Date(performedAt).toISOString())
                : "—"}
            </span>
          </p>
        </div>

        <div>
          <label htmlFor="maintenance-notes" className="label">
            Notes
          </label>
          <textarea
            id="maintenance-notes"
            className="textarea min-h-24"
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            maxLength={4000}
            placeholder="Findings, parts used, follow-up needed…"
          />
        </div>

        {error ? <ErrorState error={error} compact /> : null}
        {created ? (
          <Notice tone="success" title="Maintenance record saved" icon={CheckCircle2}>
            Entry #{created.id} added for {created.robot_id} at {formatUtc(created.performed_at)}.
          </Notice>
        ) : null}

        <button type="submit" className="btn btn-primary w-full" disabled={submitting || !robotId}>
          <Plus className="h-4 w-4" aria-hidden="true" />
          {submitting ? "Saving record…" : "Add maintenance record"}
        </button>
        <p className="text-[10px] leading-relaxed text-slate-600">
          Maintenance entries do not change telemetry or risk scores; they are an operational
          history only. A real system would use work-order and CMMS identifiers.
        </p>
      </form>
    </Panel>
  );
}

function HistoryList({
  robotFilter,
  page,
  onPageChange,
  onClearFilter,
}: {
  robotFilter: string;
  page: number;
  onPageChange: (page: number) => void;
  onClearFilter: () => void;
}) {
  const { data, error, loading, refreshing, refresh } = usePolling(
    () =>
      api.maintenance({
        robot_id: robotFilter || undefined,
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      }),
    30000,
  );
  const total = data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <Panel
      title="Maintenance history"
      subtitle={
        data
          ? `${total} record${total === 1 ? "" : "s"}${robotFilter ? ` for ${robotFilter}` : " across the fleet"}`
          : "Loading maintenance history…"
      }
      action={
        <div className="flex items-center gap-2">
          {robotFilter ? (
            <button type="button" className="btn btn-ghost btn-sm" onClick={onClearFilter}>
              All robots
            </button>
          ) : null}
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
        </div>
      }
      contentClassName="p-0"
    >
      {error && !data ? (
        <div className="p-4">
          <ErrorState error={error} onRetry={refresh} />
        </div>
      ) : loading && !data ? (
        <div className="p-4">
          <LoadingPanel rows={6} label="Loading maintenance history" />
        </div>
      ) : !data || data.items.length === 0 ? (
        <div className="p-4">
          <EmptyState
            title="No maintenance records"
            message={
              robotFilter
                ? `No records for ${robotFilter}. Log the first entry on the left or clear the filter.`
                : "No fleet maintenance records yet. Use the form on the left to log the first entry."
            }
            icon={ClipboardList}
          />
        </div>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="table-base min-w-[760px]">
              <thead>
                <tr>
                  <th scope="col">Event</th>
                  <th scope="col">Robot</th>
                  <th scope="col">Performed (UTC)</th>
                  <th scope="col">Technician</th>
                  <th scope="col">Notes</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((event) => (
                  <tr key={event.id}>
                    <td className="max-w-xs">
                      <div className="text-xs font-medium text-slate-200">{event.title}</div>
                      <div className="mt-0.5 flex items-center gap-1.5 text-[9px] uppercase tracking-wide text-cyan-300/70">
                        <Wrench className="h-2.5 w-2.5" aria-hidden="true" />
                        {event.event_type.replaceAll("_", " ")}
                      </div>
                      <div className="mt-0.5 text-[9px] text-slate-600">#{event.id}</div>
                    </td>
                    <td className="whitespace-nowrap font-mono text-xs text-slate-300">
                      {event.robot_id}
                    </td>
                    <td className="whitespace-nowrap font-mono text-[11px] text-slate-400">
                      <div>{formatUtc(event.performed_at)}</div>
                      <div className="mt-0.5 text-[9px] text-slate-600">
                        recorded {formatRelative(event.created_at)}
                      </div>
                    </td>
                    <td className="whitespace-nowrap text-xs text-slate-400">
                      {event.technician || "—"}
                    </td>
                    <td className="max-w-sm">
                      {event.notes ? (
                        <details className="group">
                          <summary className="cursor-pointer list-none text-[11px] text-slate-400 marker:hidden">
                            <span className="line-clamp-2 group-open:hidden">{event.notes}</span>
                            <span className="hidden group-open:inline">{event.notes}</span>
                          </summary>
                          <span className="hidden text-[9px] text-slate-600 group-open:inline">
                            Click to collapse
                          </span>
                        </details>
                      ) : (
                        <span className="text-[11px] text-slate-600">No notes</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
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
        </>
      )}
    </Panel>
  );
}

export default function MaintenancePage() {
  const robots = usePolling(() => api.robots(), 30000);
  const [filterRobot, setFilterRobot] = useState("");
  const [page, setPage] = useState(0);
  const [version, setVersion] = useState(0);
  const robotList = robots.data?.items ?? [];

  useEffect(() => {
    setPage(0);
  }, [filterRobot, version]);

  const defaultRobot = useMemo(
    () => filterRobot || robotList[0]?.robot_id || "Robot-01",
    [filterRobot, robotList],
  );

  return (
    <div>
      <PageHeader
        eyebrow="Maintenance"
        title="Maintenance history and records"
        description="Log completed interventions and review maintenance history by robot. All timestamps are displayed in UTC."
        actions={
          <div>
            <label htmlFor="maintenance-filter" className="label">
              History filter
            </label>
            <select
              id="maintenance-filter"
              className="select min-w-52"
              value={filterRobot}
              onChange={(event) => setFilterRobot(event.target.value)}
            >
              <option value="">All robots</option>
              {robotList.map((robot) => (
                <option key={robot.robot_id} value={robot.robot_id}>
                  {robot.name === robot.robot_id
                    ? robot.robot_id
                    : `${robot.robot_id} · ${robot.name}`}
                </option>
              ))}
            </select>
          </div>
        }
      />

      {robots.error && !robots.data ? (
        <div className="mb-4">
          <ErrorState error={robots.error} onRetry={robots.refresh} compact />
        </div>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-[380px_minmax(0,1fr)]">
        <NewMaintenanceForm
          robots={robotList}
          defaultRobotId={defaultRobot}
          onCreated={() => setVersion((value) => value + 1)}
        />
        <HistoryList
          key={`${filterRobot}-${page}-${version}`}
          robotFilter={filterRobot}
          page={page}
          onPageChange={setPage}
          onClearFilter={() => setFilterRobot("")}
        />
      </div>
    </div>
  );
}
