export type RiskCategory = "Low" | "Medium" | "High" | "Unknown";
export type RobotStatus = "Online" | "Degraded" | "Offline";
export type AlertSeverity = "info" | "warning" | "critical";
export type AlertStatus = "open" | "acknowledged" | "resolved";

export interface RobotSnapshot {
  robot_id: string;
  name: string;
  model: string;
  dof: number;
  profile: string;
  platform: "arm" | "composite";
  scenario_key: string;
  scenario_description: string;
  online: boolean;
  status: RobotStatus;
  mode: string | null;
  task: string | null;
  health_score: number | null;
  anomaly_score: number | null;
  anomaly_threshold: number | null;
  maintenance_risk_score: number | null;
  risk_category: RiskCategory;
  anomaly_frequency: number | null;
  active_alerts: number;
  last_telemetry_at: string | null;
  last_assessment_at: string | null;
  connection_ok: boolean | null;
  latest_synthetic_label: string | null;
  data_source: string;
  simulated: boolean;
}

export interface LatestTelemetry {
  timestamp: string;
  j1: number;
  j2: number;
  j3: number;
  j4: number;
  j5: number;
  j6: number;
  v1: number | null;
  v2: number | null;
  v3: number | null;
  v4: number | null;
  v5: number | null;
  v6: number | null;
  tracking_error_deg: number | null;
  current_a: number | null;
  temperature_c: number | null;
  vibration_mm_s: number | null;
  latency_ms: number | null;
  connection_ok: boolean;
  mode: string;
  task: string;
  synthetic_anomaly: string | null;
  data_source: string;
  data_quality: string;
  component?: "arm" | "agv" | "both";
  pose_x_m: number | null;
  pose_y_m: number | null;
  pose_yaw_rad: number | null;
  linear_speed_m_s: number | null;
  angular_speed_rad_s: number | null;
  battery_pct: number | null;
  charging: boolean | null;
  nav_state: string | null;
  lidar_ok: boolean | null;
  classification_label: string | null;
  classification_confidence: number | null;
}

export interface Baseline {
  temperature_mean_c: number;
  vibration_mean_mm_s: number;
  current_mean_a: number;
  current_spike_threshold_a: number;
  latency_mean_ms: number;
  tracking_error_mean_deg: number;
  configuration_id: string;
  tool_id: string;
  baseline_source: string;
  calibrated_at: string | null;
  calibration_samples: number;
}

export interface RobotPose {
  robot_id: string;
  timestamp: string;
  j1: number;
  j2: number;
  j3: number;
  j4: number;
  j5: number;
  j6: number;
  connection_ok: boolean;
  mode: string;
  task: string;
  data_source: string;
  pose_x_m?: number | null;
  pose_y_m?: number | null;
  pose_yaw_rad?: number | null;
  linear_speed_m_s?: number | null;
  angular_speed_rad_s?: number | null;
  battery_pct?: number | null;
  charging?: boolean | null;
  nav_state?: string | null;
  lidar_ok?: boolean | null;
  classification_label?: string | null;
  classification_confidence?: number | null;
}

export interface JointLimit {
  joint: string;
  min: number;
  max: number;
}

export interface RobotDetail extends RobotSnapshot {
  latest_telemetry: LatestTelemetry | null;
  baseline: Baseline | null;
  joint_limits: JointLimit[];
  joint_limits_note: string;
}

export interface RobotListResponse {
  items: RobotSnapshot[];
  total: number;
  generated_at: string;
}

export interface SignalCatalogItem {
  key: string;
  label: string;
  unit: string;
  group: string;
}

export interface TelemetryPoint {
  timestamp: string;
  j1: number | null;
  j2: number | null;
  j3: number | null;
  j4: number | null;
  j5: number | null;
  j6: number | null;
  v1: number | null;
  v2: number | null;
  v3: number | null;
  v4: number | null;
  v5: number | null;
  v6: number | null;
  tracking_error_deg: number | null;
  current_a: number | null;
  temperature_c: number | null;
  vibration_mm_s: number | null;
  latency_ms: number | null;
  connection_ok_ratio: number | null;
  sample_count: number;
}

export interface TelemetryResponse {
  robot_id: string;
  from_timestamp: string;
  to_timestamp: string;
  bucket_seconds: number;
  range_label: string;
  source: string;
  simulated: boolean;
  points: TelemetryPoint[];
  signals: SignalCatalogItem[];
  sample_count: number;
  coverage_note: string;
}

export interface AnomalyContribution {
  key: string;
  label: string;
  available: boolean;
  score_impact: number | null;
  contribution_pct: number | null;
}

export interface RiskComponent {
  key: string;
  label: string;
  weight: number;
  severity_pct: number | null;
  observed: number | null;
  reference: number | null;
  unit: string;
  available: boolean;
  note: string | null;
  contribution: number | null;
  weight_pct: number | null;
}

export interface TopFeature {
  key: string;
  label: string;
  unit: string;
  available: boolean;
  observed: number | null;
  reference: number | null;
  anomaly_contribution_pct: number | null;
  anomaly_score_impact: number | null;
  risk_contribution: number | null;
  risk_severity_pct: number | null;
  rank: number;
}

export interface Explanation {
  id: number | null;
  robot_id: string;
  assessment_timestamp: string;
  anomaly_score: number;
  anomaly_threshold: number;
  maintenance_risk_score: number;
  risk_category: RiskCategory;
  health_score: number;
  detected: string;
  onset_at: string | null;
  onset_text: string;
  top_features: TopFeature[];
  anomaly_contributions: AnomalyContribution[];
  risk_components: RiskComponent[];
  narrative: string;
  recommended_inspection: string[];
  data_warnings: string[];
  model_notes: string[];
  data_source: string;
  anomaly_frequency: number;
  window_start: string | null;
  window_end: string | null;
  sample_count: number;
}

export interface TrendPoint {
  timestamp: string;
  anomaly_score: number;
  maintenance_risk_score: number;
  risk_category: RiskCategory;
  health_score: number;
}

export interface RobotHealthResponse {
  robot_id: string;
  generated_at: string;
  current: Explanation | null;
  trend: TrendPoint[];
  active_alerts: number;
  assessment_interval_note: string;
}

export interface ExplanationListResponse {
  items: Explanation[];
  total: number;
  limit: number;
  offset: number;
}

export interface Alert {
  id: number;
  robot_id: string;
  severity: AlertSeverity;
  source: string;
  title: string;
  message: string;
  status: AlertStatus;
  triggered_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  note: string | null;
}

export interface AlertListResponse {
  items: Alert[];
  total: number;
  limit: number;
  offset: number;
}

export interface MaintenanceEvent {
  id: number;
  robot_id: string;
  event_type: string;
  title: string;
  technician: string | null;
  notes: string;
  performed_at: string;
  created_at: string;
}

export interface MaintenanceListResponse {
  items: MaintenanceEvent[];
  total: number;
  limit: number;
  offset: number;
}

export interface MaintenanceCreate {
  robot_id: string;
  event_type: string;
  title: string;
  technician?: string | null;
  notes: string;
  performed_at: string;
}

export interface ManualEvent {
  robot_id: string;
  scenario: string;
  magnitude: number;
  started_at: string;
  expires_at: string;
  label: string;
  active: boolean;
}

export interface Scenario {
  key: string;
  label: string;
  description: string;
}

export interface SimulationStatus {
  running: boolean;
  paused: boolean;
  available: boolean;
  provider: string;
  provider_kind: string;
  seed: number;
  interval_seconds: number;
  anchor_at: string | null;
  last_tick_at: string | null;
  last_assessment_at: string | null;
  telemetry_rows: number;
  manual_events: ManualEvent[];
  scenarios: Scenario[];
  anomaly_threshold: number;
  risk_medium_threshold: number;
  risk_high_threshold: number;
  message: string;
}

export interface SimulationActionResponse {
  status: SimulationStatus;
  message: string;
}

export interface TriggerAnomalyPayload {
  robot_id: string;
  scenario: string;
  duration_seconds?: number;
  magnitude?: number;
}

export type TelemetryRange = "15m" | "1h" | "24h" | "7d";

export interface ApiErrorShape {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
}
