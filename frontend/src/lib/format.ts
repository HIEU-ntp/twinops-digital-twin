import type { RiskCategory, RobotStatus } from "@/types";

const utcDate = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  year: "numeric",
  month: "short",
  day: "2-digit",
});

const utcDateTime = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  year: "numeric",
  month: "short",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

const utcTime = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  hour: "2-digit",
  minute: "2-digit",
});

export function formatUtc(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return `${utcDateTime.format(date)} UTC`;
}

export function formatUtcDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return `${utcDate.format(date)} UTC`;
}

export function formatUtcTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return `${utcTime.format(date)} UTC`;
}

export function formatChartTime(epochMs: number): string {
  return utcTime.format(new Date(epochMs));
}

export function formatChartDay(epochMs: number): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC",
    month: "short",
    day: "2-digit",
  }).format(new Date(epochMs));
}

export function formatChartTimestamp(epochMs: number): string {
  return `${utcDateTime.format(new Date(epochMs))} UTC`;
}

export function formatRelative(value: string | null | undefined): string {
  if (!value) return "never";
  const date = new Date(value);
  const seconds = Math.max(0, Math.round((Date.now() - date.getTime()) / 1000));
  if (seconds < 10) return "just now";
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

export function formatNumber(
  value: number | null | undefined,
  digits = 1,
  fallback = "—",
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return fallback;
  return value.toLocaleString("en-GB", {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  });
}

export function formatSignalValue(
  value: number | null | undefined,
  unit: string,
  digits = 1,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (unit === "%") return `${formatNumber(value * 100, digits)}%`;
  return `${formatNumber(value, digits)}${unit ? ` ${unit}` : ""}`;
}

export function formatInteger(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return Math.round(value).toLocaleString("en-GB");
}

export function formatDurationShort(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  if (seconds < 86400) return `${(seconds / 3600).toFixed(seconds < 7200 ? 1 : 0)}h`;
  return `${Math.round(seconds / 86400)}d`;
}

export interface Tone {
  label: string;
  text: string;
  bg: string;
  border: string;
  dot: string;
  bar: string;
}

export function riskTone(category: RiskCategory | string): Tone {
  switch (category) {
    case "Low":
      return {
        label: "Low risk",
        text: "text-emerald-300",
        bg: "bg-emerald-500/10",
        border: "border-emerald-500/30",
        dot: "bg-emerald-400",
        bar: "bg-emerald-400",
      };
    case "Medium":
      return {
        label: "Medium risk",
        text: "text-amber-300",
        bg: "bg-amber-500/10",
        border: "border-amber-500/30",
        dot: "bg-amber-400",
        bar: "bg-amber-400",
      };
    case "High":
      return {
        label: "High risk",
        text: "text-rose-300",
        bg: "bg-rose-500/10",
        border: "border-rose-500/30",
        dot: "bg-rose-400",
        bar: "bg-rose-400",
      };
    default:
      return {
        label: "Unknown risk",
        text: "text-slate-300",
        bg: "bg-slate-500/10",
        border: "border-slate-600/40",
        dot: "bg-slate-400",
        bar: "bg-slate-400",
      };
  }
}

export function statusTone(status: RobotStatus): Tone {
  switch (status) {
    case "Online":
      return {
        label: "Online",
        text: "text-emerald-300",
        bg: "bg-emerald-500/10",
        border: "border-emerald-500/30",
        dot: "bg-emerald-400",
        bar: "bg-emerald-400",
      };
    case "Degraded":
      return {
        label: "Degraded",
        text: "text-amber-300",
        bg: "bg-amber-500/10",
        border: "border-amber-500/30",
        dot: "bg-amber-400",
        bar: "bg-amber-400",
      };
    default:
      return {
        label: "Offline",
        text: "text-slate-300",
        bg: "bg-slate-500/10",
        border: "border-slate-600/40",
        dot: "bg-slate-500",
        bar: "bg-slate-500",
      };
  }
}

export function healthTone(score: number | null | undefined): Tone {
  if (score === null || score === undefined) return riskTone("Unknown");
  if (score >= 75) return riskTone("Low");
  if (score >= 50) return riskTone("Medium");
  return riskTone("High");
}

export function severityClasses(severity: string): string {
  switch (severity) {
    case "critical":
      return "border-rose-500/40 bg-rose-500/10 text-rose-300";
    case "warning":
      return "border-amber-500/40 bg-amber-500/10 text-amber-300";
    default:
      return "border-sky-500/40 bg-sky-500/10 text-sky-300";
  }
}

export function alertStatusClasses(status: string): string {
  switch (status) {
    case "open":
      return "border-rose-500/30 bg-rose-500/10 text-rose-300";
    case "acknowledged":
      return "border-amber-500/30 bg-amber-500/10 text-amber-300";
    default:
      return "border-emerald-500/30 bg-emerald-500/10 text-emerald-300";
  }
}

export function cn(...classes: Array<string | false | null | undefined>): string {
  return classes.filter(Boolean).join(" ");
}
