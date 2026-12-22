import {
  AlertTriangle,
  ChevronRight,
  Info,
  type LucideIcon,
  RefreshCw,
} from "lucide-react";
import { useId, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { RiskCategory, RobotStatus } from "@/types";
import { cn, riskTone, statusTone } from "@/lib/format";

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-8 flex flex-col gap-5 border-b border-slate-700 pb-6 lg:flex-row lg:items-end lg:justify-between">
      <div className="max-w-3xl">
        {eyebrow ? <div className="eyebrow">[{eyebrow}]</div> : null}
        <h1 className="mt-2 text-[30px] font-bold leading-[1.08] tracking-[-0.03em] text-slate-100 sm:text-[38px]">
          {title}
        </h1>
        {description ? (
          <p className="mt-3 max-w-2xl text-[12px] leading-relaxed text-slate-400 sm:text-[13px]">
            {description}
          </p>
        ) : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-end gap-2">{actions}</div> : null}
    </div>
  );
}

export function SectionHeading({
  index,
  title,
  description,
  action,
}: {
  index: string;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="mb-3 flex flex-wrap items-end justify-between gap-2 border-b border-slate-700 pb-2">
      <div>
        <div className="flex items-baseline gap-2">
          <span className="text-[9px] tracking-[0.14em] text-slate-500">[{index}]</span>
          <h2 className="text-[12px] font-bold uppercase tracking-[0.12em] text-slate-100">
            {title}
          </h2>
        </div>
        {description ? (
          <p className="mt-1 max-w-3xl text-[10px] leading-relaxed text-slate-500">
            {description}
          </p>
        ) : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}

export function Panel({
  title,
  subtitle,
  action,
  children,
  className,
  contentClassName,
  headingLevel = 2,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  contentClassName?: string;
  headingLevel?: 2 | 3;
}) {
  const Heading = headingLevel === 3 ? "h3" : "h2";
  return (
    <section className={cn("panel", className)}>
      {title || action ? (
        <div className="panel-header">
          <div className="min-w-0">
            {title ? (
              <Heading className="text-[11px] font-bold uppercase tracking-[0.12em] text-slate-100">
                {title}
              </Heading>
            ) : null}
            {subtitle ? (
              <p className="mt-1 text-[10px] leading-relaxed text-slate-500">{subtitle}</p>
            ) : null}
          </div>
          {action ? <div className="shrink-0">{action}</div> : null}
        </div>
      ) : null}
      <div className={cn("p-4", contentClassName)}>{children}</div>
    </section>
  );
}

export function Badge({
  children,
  className,
  dot,
}: {
  children: ReactNode;
  className?: string;
  dot?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-[4px] border px-2 py-0.5 text-[9px] font-medium uppercase tracking-[0.08em]",
        className,
      )}
    >
      {dot ? <span className={cn("h-1 w-1", dot)} /> : null}
      {children}
    </span>
  );
}

export function RiskBadge({ category }: { category: RiskCategory | string }) {
  const tone = riskTone(category);
  return (
    <Badge className={cn(tone.border, tone.bg, tone.text)} dot={tone.dot}>
      {tone.label}
    </Badge>
  );
}

export function StatusBadge({ status }: { status: RobotStatus }) {
  const tone = statusTone(status);
  return (
    <Badge className={cn(tone.border, tone.bg, tone.text)} dot={tone.dot}>
      {tone.label}
    </Badge>
  );
}

export function HelpTip({
  text,
  label = "More information",
  align = "right",
  className,
}: {
  text: ReactNode;
  label?: string;
  align?: "left" | "right";
  className?: string;
}) {
  const tooltipId = useId();
  return (
    <span className={cn("group/help relative inline-flex", className)}>
      <button
        type="button"
        aria-label={label}
        aria-describedby={tooltipId}
        className="inline-flex h-4 w-4 items-center justify-center rounded-[2px] text-slate-500 transition-colors hover:bg-slate-900 hover:text-slate-200"
      >
        <Info className="h-3 w-3" aria-hidden="true" />
      </button>
      <span
        id={tooltipId}
        role="tooltip"
        className={cn(
          "pointer-events-none absolute top-full z-50 mt-2 w-64 max-w-[calc(100vw-2rem)] rounded-[4px] border border-slate-700 bg-surface-950 px-3 py-2 text-left text-[10px] font-normal normal-case leading-relaxed tracking-normal text-slate-300 opacity-0 transition-opacity duration-150 group-hover/help:opacity-100 group-focus-within/help:opacity-100 group-hover/metric:opacity-100 group-focus-within/metric:opacity-100",
          align === "right" ? "right-0" : "left-0",
        )}
      >
        {text}
        <span
          aria-hidden="true"
          className={cn(
            "absolute -top-[5px] h-2.5 w-2.5 rotate-45 border-l border-t border-slate-700 bg-surface-950",
            align === "right" ? "right-3" : "left-3",
          )}
        />
      </span>
    </span>
  );
}

export function MetricCard({
  label,
  value,
  hint,
  help,
  icon: Icon,
  tone = "text-slate-100",
  className,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  help?: ReactNode;
  icon?: LucideIcon;
  tone?: string;
  className?: string;
}) {
  return (
    <div className={cn("group/metric panel p-4", className)}>
      <div className="flex items-start justify-between gap-2">
        <div className="mono-label">{label}</div>
        <div className="flex items-center gap-1.5">
          {help ? <HelpTip text={help} label={`About ${label}`} /> : null}
          {Icon ? <Icon className="h-3.5 w-3.5 text-slate-600" aria-hidden="true" /> : null}
        </div>
      </div>
      <div
        className={cn(
          "mt-3 text-[28px] font-bold leading-none tracking-[-0.04em] tabular-nums sm:text-[32px]",
          tone,
        )}
      >
        {value}
      </div>
      {hint ? <div className="mt-2 text-[10px] leading-relaxed text-slate-500">{hint}</div> : null}
    </div>
  );
}

export function EmptyState({
  title,
  message,
  icon: Icon = Info,
  action,
}: {
  title: string;
  message: string;
  icon?: LucideIcon;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center border border-dashed border-slate-700 px-6 py-12 text-center">
      <span className="flex h-8 w-8 items-center justify-center border border-slate-700">
        <Icon className="h-4 w-4 text-slate-500" aria-hidden="true" />
      </span>
      <h3 className="mt-3 text-[11px] font-bold uppercase tracking-[0.1em] text-slate-200">{title}</h3>
      <p className="mt-1.5 max-w-md text-[10px] leading-relaxed text-slate-500">{message}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  error,
  onRetry,
  compact = false,
}: {
  error: Error;
  onRetry?: () => void;
  compact?: boolean;
}) {
  return (
    <div
      role="alert"
      className={cn(
        "border border-rose-400/40 border-l-2 border-l-rose-400 bg-rose-500/5 p-4",
        compact ? "" : "sm:p-5",
      )}
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-300" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="text-[11px] font-bold uppercase tracking-[0.08em] text-rose-200">
            Could not load data
          </div>
          <p className="mt-1 break-words text-[10px] leading-relaxed text-rose-200/70">
            {error.message}
          </p>
          {onRetry ? (
            <button type="button" className="btn btn-ghost btn-sm mt-3" onClick={onRetry}>
              <RefreshCw className="h-3 w-3" aria-hidden="true" />
              Retry
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export function LoadingPanel({ rows = 4, label = "Loading data" }: { rows?: number; label?: string }) {
  return (
    <div className="space-y-2" role="status" aria-live="polite" aria-label={label}>
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="skeleton h-9 w-full" style={{ opacity: 1 - index * 0.12 }} />
      ))}
      <span className="sr-only">{label}</span>
    </div>
  );
}

export function LoadingCards({ count = 7 }: { count?: number }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2" role="status" aria-label="Loading robots">
      {Array.from({ length: count }).map((_, index) => (
        <div key={index} className="panel space-y-3 p-4">
          <div className="flex justify-between">
            <div className="skeleton h-3 w-24" />
            <div className="skeleton h-4 w-16" />
          </div>
          <div className="skeleton h-8 w-40" />
          <div className="skeleton h-1 w-full" />
          <div className="grid grid-cols-3 gap-2">
            <div className="skeleton h-8" />
            <div className="skeleton h-8" />
            <div className="skeleton h-8" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function Notice({
  tone = "info",
  title,
  children,
  icon: Icon,
  className,
}: {
  tone?: "info" | "warning" | "danger" | "success";
  title?: ReactNode;
  children: ReactNode;
  icon?: LucideIcon;
  className?: string;
}) {
  const styles = {
    info: "border-sky-500/30 border-l-sky-500 text-sky-200",
    warning: "border-amber-500/30 border-l-amber-500 text-amber-200",
    danger: "border-rose-500/30 border-l-rose-500 text-rose-200",
    success: "border-emerald-500/30 border-l-emerald-500 text-emerald-200",
  }[tone];
  return (
    <div className={cn("border border-l-2 p-3", styles, className)}>
      <div className="flex items-start gap-2.5">
        {Icon ? <Icon className="mt-0.5 h-3.5 w-3.5 shrink-0 opacity-80" aria-hidden="true" /> : null}
        <div className="min-w-0 text-[10px] leading-relaxed">
          {title ? (
            <div className="mb-0.5 text-[10px] font-bold uppercase tracking-[0.08em]">{title}</div>
          ) : null}
          <div className="opacity-80">{children}</div>
        </div>
      </div>
    </div>
  );
}

export function ViewLink({ to, label }: { to: string; label: string }) {
  return (
    <Link
      to={to}
      className="inline-flex items-center gap-0.5 text-[10px] font-medium uppercase tracking-[0.08em] text-cyan-300 transition-colors hover:text-cyan-200"
    >
      {label}
      <ChevronRight className="h-3 w-3" aria-hidden="true" />
    </Link>
  );
}

export function ProgressBar({
  value,
  max = 100,
  className,
  barClassName,
  label,
}: {
  value: number | null | undefined;
  max?: number;
  className?: string;
  barClassName?: string;
  label?: string;
}) {
  const safe = value === null || value === undefined ? 0 : Math.max(0, Math.min(max, value));
  const pct = max > 0 ? (safe / max) * 100 : 0;
  return (
    <div
      className={cn("h-1 w-full overflow-hidden bg-slate-900", className)}
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={Math.round(safe)}
      aria-label={label}
    >
      <div
        className={cn("h-full transition-[width]", barClassName ?? "bg-cyan-400")}
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}
