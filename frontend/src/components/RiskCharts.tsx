import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatNumber } from "@/lib/format";
import type { RiskCategory, RiskComponent } from "@/types";

interface ContributionDatum {
  key: string;
  label: string;
  points: number;
  severity: number;
  weight: number;
  color: string;
}

function severityColor(severity: number): string {
  if (severity >= 67) return "#ff3b30";
  if (severity >= 34) return "#e08600";
  return "#248a3d";
}

function ContributionTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{ payload?: ContributionDatum }>;
}) {
  const datum = payload?.[0]?.payload;
  if (!active || !datum) return null;
  return (
    <div className="rounded-[4px] border border-slate-700 bg-surface-950 px-3 py-2">
      <div className="font-mono text-[10px] text-slate-300">{datum.label}</div>
      <div className="mt-1 flex items-center justify-between gap-4 text-[9px] text-slate-500">
        <span>Contribution</span>
        <span className="font-mono tabular-nums text-slate-200">
          {formatNumber(datum.points, 1)} pts
        </span>
      </div>
      <div className="flex items-center justify-between gap-4 text-[9px] text-slate-500">
        <span>Severity</span>
        <span className="font-mono tabular-nums">{formatNumber(datum.severity, 0)}%</span>
      </div>
      <div className="flex items-center justify-between gap-4 text-[9px] text-slate-500">
        <span>Normalized weight</span>
        <span className="font-mono tabular-nums">{formatNumber(datum.weight, 0)}%</span>
      </div>
    </div>
  );
}

export function RiskContributionChart({
  components,
  score,
}: {
  components: RiskComponent[];
  score: number;
}) {
  const data: ContributionDatum[] = components
    .filter(
      (component) =>
        component.available && component.contribution !== null && component.contribution > 0,
    )
    .map((component) => ({
      key: component.key,
      label: component.label.replace(" (24h)", ""),
      points: component.contribution ?? 0,
      severity: component.severity_pct ?? 0,
      weight: component.weight_pct ?? 0,
      color: severityColor(component.severity_pct ?? 0),
    }))
    .sort((a, b) => b.points - a.points);

  if (data.length === 0) {
    return (
      <div className="flex h-[260px] items-center justify-center border border-dashed border-slate-700 text-[10px] text-slate-500">
        No available risk components contributed to this score.
      </div>
    );
  }

  const maximum = Math.max(10, Math.ceil(Math.max(score, ...data.map((item) => item.points))));

  return (
    <div
      style={{ width: "100%", height: 300 }}
      role="img"
      aria-label="Horizontal bar chart of maintenance risk contribution by component."
    >
      <ResponsiveContainer width="100%" height="100%">
        <BarChart
          data={data}
          layout="vertical"
          margin={{ top: 8, right: 24, left: 0, bottom: 0 }}
          barCategoryGap="28%"
        >
          <CartesianGrid stroke="#e7e3e1" strokeDasharray="3 4" horizontal={false} />
          <XAxis
            type="number"
            domain={[0, maximum]}
            tick={{ fill: "#6e6e73", fontSize: 9 }}
            tickLine={false}
            axisLine={{ stroke: "#d8d4d2" }}
            tickFormatter={(value: number) => formatNumber(value, 0)}
          />
          <YAxis
            type="category"
            dataKey="label"
            width={164}
            tick={{ fill: "#6e6e73", fontSize: 9 }}
            tickLine={false}
            axisLine={{ stroke: "#d8d4d2" }}
          />
          <Tooltip content={<ContributionTooltip />} cursor={{ fill: "#f1eeee" }} />
          <Bar dataKey="points" name="Risk points" isAnimationActive={false}>
            {data.map((entry) => (
              <Cell key={entry.key} fill={entry.color} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function RiskGauge({
  score,
  category,
}: {
  score: number;
  category: RiskCategory | string;
}) {
  const clamped = Math.max(0, Math.min(100, score));
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <div>
          <div className="mono-label">Current risk score</div>
          <div className="mt-1 text-[38px] font-bold leading-none tabular-nums text-slate-100">
            {formatNumber(clamped, 1)}
          </div>
        </div>
        <div className="text-right">
          <div className="mono-label">Category</div>
          <div className="mt-1 text-[12px] font-bold uppercase tracking-[0.1em] text-slate-200">
            {category}
          </div>
        </div>
      </div>

      <div className="relative mt-5 h-4 w-full" aria-label={`Risk score ${clamped} of 100`}>
        <div className="flex h-2 w-full">
          <div className="w-[30%] border-r border-slate-950 bg-emerald-500/30" />
          <div className="w-[30%] border-r border-slate-950 bg-amber-500/30" />
          <div className="w-[40%] bg-rose-500/30" />
        </div>
        <div
          className="absolute -top-1 h-4 w-[2px] bg-slate-100"
          style={{ left: `calc(${clamped}% - 1px)` }}
        />
      </div>
      <div className="mt-2 flex justify-between font-mono text-[8px] uppercase tracking-[0.08em] text-slate-500">
        <span>0 low</span>
        <span>30 medium</span>
        <span>60 high</span>
        <span>100</span>
      </div>

      <dl className="mt-5 divide-y divide-slate-800 text-[10px]">
        <div className="flex justify-between gap-3 py-2">
          <dt className="text-slate-500">Points to High</dt>
          <dd className="font-mono tabular-nums text-slate-300">
            {clamped >= 60 ? "above High" : `${formatNumber(60 - clamped, 1)} pts`}
          </dd>
        </div>
        <div className="flex justify-between gap-3 py-2">
          <dt className="text-slate-500">Points to Medium</dt>
          <dd className="font-mono tabular-nums text-slate-300">
            {clamped >= 30 ? "Medium or above" : `${formatNumber(30 - clamped, 1)} pts`}
          </dd>
        </div>
        <div className="flex justify-between gap-3 py-2">
          <dt className="text-slate-500">Band model</dt>
          <dd className="text-slate-300">30 / 60 defaults</dd>
        </div>
      </dl>
    </div>
  );
}
