import type {
  Alert,
  AlertListResponse,
  ApiErrorShape,
  ExplanationListResponse,
  MaintenanceCreate,
  MaintenanceEvent,
  MaintenanceListResponse,
  RobotDetail,
  RobotHealthResponse,
  RobotListResponse,
  SimulationActionResponse,
  SimulationStatus,
  TelemetryRange,
  TelemetryResponse,
  TriggerAnomalyPayload,
} from "@/types";

export const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

export function streamUrl(path: string): string {
  return `${API_BASE}${path}`;
}

export class ApiError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(message: string, status = 0, code = "network_error", details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      headers: {
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
      ...init,
    });
  } catch (error) {
    throw new ApiError(
      error instanceof Error
        ? `Cannot reach the API. ${error.message}`
        : "Cannot reach the API.",
      0,
      "network_error",
    );
  }
  if (!response.ok) {
    let body: ApiErrorShape | null = null;
    try {
      body = (await response.json()) as ApiErrorShape;
    } catch {
      // Non-JSON error response.
    }
    throw new ApiError(
      body?.error?.message ?? `Request failed with HTTP ${response.status}.`,
      response.status,
      body?.error?.code ?? "http_error",
      body?.error?.details,
    );
  }
  return (await response.json()) as T;
}

function queryString(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const value = search.toString();
  return value ? `?${value}` : "";
}

export const api = {
  robots: () => request<RobotListResponse>("/api/robots"),
  robot: (robotId: string) => request<RobotDetail>(`/api/robots/${robotId}`),
  telemetry: (
    robotId: string,
    range: TelemetryRange,
    signals?: string[],
  ) =>
    request<TelemetryResponse>(
      `/api/robots/${robotId}/telemetry${queryString({
        range,
        signals: signals?.length ? signals.join(",") : undefined,
      })}`,
    ),
  health: (robotId: string, hours = 24) =>
    request<RobotHealthResponse>(
      `/api/robots/${robotId}/health${queryString({ hours })}`,
    ),
  explanations: (robotId: string, limit = 20, offset = 0) =>
    request<ExplanationListResponse>(
      `/api/robots/${robotId}/explanations${queryString({ limit, offset })}`,
    ),
  alerts: (params: {
    robot_id?: string;
    severity?: string;
    status?: string;
    limit?: number;
    offset?: number;
  }) => request<AlertListResponse>(`/api/alerts${queryString(params)}`),
  acknowledgeAlert: (alertId: number, note?: string) =>
    request<Alert>(`/api/alerts/${alertId}/acknowledge`, {
      method: "POST",
      body: JSON.stringify(note ? { note } : {}),
    }),
  resolveAlert: (alertId: number, note?: string) =>
    request<Alert>(`/api/alerts/${alertId}/resolve`, {
      method: "POST",
      body: JSON.stringify(note ? { note } : {}),
    }),
  maintenance: (params: { robot_id?: string; limit?: number; offset?: number }) =>
    request<MaintenanceListResponse>(
      `/api/maintenance${queryString(params)}`,
    ),
  createMaintenance: (payload: MaintenanceCreate) =>
    request<MaintenanceEvent>("/api/maintenance", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  simulationStatus: () =>
    request<SimulationStatus>("/api/simulation/status"),
  startSimulation: () =>
    request<SimulationActionResponse>("/api/simulation/start", { method: "POST" }),
  pauseSimulation: () =>
    request<SimulationActionResponse>("/api/simulation/pause", { method: "POST" }),
  resetSimulation: () =>
    request<SimulationActionResponse>("/api/simulation/reset", { method: "POST" }),
  triggerAnomaly: (payload: TriggerAnomalyPayload) =>
    request<SimulationActionResponse>("/api/simulation/trigger-anomaly", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
