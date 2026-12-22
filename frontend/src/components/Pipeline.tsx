import type { ReactNode } from "react";
import { cn } from "@/lib/format";

export type PipelineTone = "neutral" | "good" | "warn" | "bad" | "accent";

export interface PipelineStage {
  id: string;
  label: string;
  value: ReactNode;
  detail?: ReactNode;
  tone?: PipelineTone;
}

const TONE_DOT: Record<PipelineTone, string> = {
  neutral: "bg-slate-500",
  good: "bg-emerald-400",
  warn: "bg-amber-400",
  bad: "bg-rose-400",
  accent: "bg-cyan-400",
};

const TONE_TEXT: Record<PipelineTone, string> = {
  neutral: "text-slate-200",
  good: "text-emerald-300",
  warn: "text-amber-300",
  bad: "text-rose-300",
  accent: "text-cyan-300",
};

export default function Pipeline({
  stages,
  dark = false,
  className,
}: {
  stages: PipelineStage[];
  dark?: boolean;
  className?: string;
}) {
  return (
    <ol
      className={cn(
        "grid grid-cols-2 border-l border-t sm:grid-cols-3 lg:grid-cols-6",
        dark ? "border-white/15" : "border-slate-700",
        className,
      )}
      aria-label="Telemetry to maintenance decision pipeline"
    >
      {stages.map((stage, index) => (
        <li
          key={stage.id}
          className={cn(
            "relative min-w-0 border-b border-r p-3",
            dark ? "border-white/15" : "border-slate-700",
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <span
              className={cn(
                "text-[9px] tracking-[0.14em]",
                dark ? "text-white/45" : "text-slate-500",
              )}
            >
              [{String(index + 1).padStart(2, "0")}]
            </span>
            <span className={cn("h-1 w-1", TONE_DOT[stage.tone ?? "neutral"])} />
          </div>
          <div
            className={cn(
              "mt-2 text-[8px] font-medium uppercase tracking-[0.14em]",
              dark ? "text-white/55" : "text-slate-500",
            )}
          >
            {stage.label}
          </div>
          <div
            className={cn(
              "mt-1 line-clamp-2 break-words text-[16px] font-bold leading-tight tracking-[-0.03em] tabular-nums",
              dark ? "text-[#fdfcfc]" : TONE_TEXT[stage.tone ?? "neutral"],
            )}
            title={typeof stage.value === "string" ? stage.value : undefined}
          >
            {stage.value}
          </div>
          {stage.detail ? (
            <div
              className={cn(
                "mt-1 line-clamp-2 text-[9px] leading-relaxed",
                dark ? "text-white/45" : "text-slate-500",
              )}
            >
              {stage.detail}
            </div>
          ) : null}
        </li>
      ))}
    </ol>
  );
}
