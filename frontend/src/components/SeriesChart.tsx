import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { TelemetryPoint } from "@/types";
import { formatChartTime, formatChartTimestamp, formatNumber } from "@/lib/format";

export interface ChartSeries {
  key: string;
  label: string;
  color: string;
  scale?: number;
  dashed?: boolean;
}

export interface ChartDatum {
  time: number;
  [key: string]: number | null;
}

interface ChartTooltipPayloadItem {
  name?: string;
  value?: number | string;
  color?: string;
  dataKey?: string | number;
}

function ChartTooltip({
  active,
  payload,
  label,
  unit,
}: {
  active?: boolean;
  payload?: ChartTooltipPayloadItem[];
  label?: number | string;
  unit: string;
}) {
  if (!active || !payload?.length) return null;
  const timestamp = typeof label === "number" ? label : Number(label);
  return (
    <div className="rounded-[4px] border border-slate-700 bg-surface-950 px-3 py-2">
      <div className="mb-1.5 font-mono text-[9px] text-slate-500">
        {Number.isFinite(timestamp) ? formatChartTimestamp(timestamp) : "—"}
      </div>
      <div className="space-y-1">
        {payload.map((entry, index) => (
          <div
            key={`${entry.dataKey ?? "series"}-${index}`}
            className="flex items-center justify-between gap-4 text-[10px]"
          >
            <span className="flex items-center gap-1.5 text-slate-500">
              <span
                className="h-1 w-1"
                style={{ backgroundColor: entry.color ?? "#6e6e73" }}
              />
              {entry.name ?? entry.dataKey}
            </span>
            <span className="font-mono tabular-nums text-slate-300">
              {typeof entry.value === "number"
                ? `${formatNumber(entry.value, 2)}${unit ? ` ${unit}` : ""}`
                : "—"}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function toChartData(
  points: Array<Record<string, unknown> & { timestamp: string }>,
  series: ChartSeries[],
): ChartDatum[] {
  return points.map((point) => {
    const row: ChartDatum = { time: Date.parse(point.timestamp) };
    for (const item of series) {
      const raw = point[item.key];
      row[item.key] =
        typeof raw === "number" && Number.isFinite(raw)
          ? raw * (item.scale ?? 1)
          : null;
    }
    return row;
  });
}

export function telemetryChartData(
  points: TelemetryPoint[],
  series: ChartSeries[],
): ChartDatum[] {
  return toChartData(
    points as unknown as Array<Record<string, unknown> & { timestamp: string }>,
    series,
  );
}

export default function SeriesChart({
  data,
  series,
  unit,
  height = 260,
  referenceLines = [],
  yDomain,
  tickFormatter,
  emptyMessage = "No samples in this time range.",
}: {
  data: ChartDatum[];
  series: ChartSeries[];
  unit: string;
  height?: number;
  referenceLines?: Array<{
    y: number;
    label: string;
    color?: string;
    labelPosition?: "insideTopLeft" | "insideTopRight" | "insideBottomLeft" | "insideBottomRight";
  }>;
  yDomain?: [number | "auto", number | "auto"];
  tickFormatter?: (value: number) => string;
  emptyMessage?: string;
}) {
  if (data.length === 0) {
    return (
      <div
        className="flex items-center justify-center border border-dashed border-slate-700 bg-surface-950 text-[10px] text-slate-500"
        style={{ height }}
      >
        {emptyMessage}
      </div>
    );
  }

  return (
    <div style={{ width: "100%", height }} role="img" aria-label={`Line chart. ${series.map((item) => item.label).join(", ")}.`}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 14, left: 0, bottom: 0 }}>
          <CartesianGrid stroke="#e7e3e1" strokeDasharray="3 4" vertical={false} />
          <XAxis
            dataKey="time"
            type="number"
            domain={["dataMin", "dataMax"]}
            tickFormatter={(value: number) => (tickFormatter ?? formatChartTime)(value)}
            tick={{ fill: "#6e6e73", fontSize: 10 }}
            tickLine={false}
            axisLine={{ stroke: "#d8d4d2" }}
            minTickGap={42}
            allowDataOverflow
          />
          <YAxis
            tick={{ fill: "#6e6e73", fontSize: 10 }}
            tickLine={false}
            axisLine={false}
            width={52}
            domain={yDomain}
            allowDataOverflow
            tickFormatter={(value: number) => formatNumber(value, Math.abs(value) < 10 ? 1 : 0)}
          />
          <Tooltip
            content={<ChartTooltip unit={unit} />}
            cursor={{ stroke: "#9a9898", strokeDasharray: "3 3" }}
          />
          <Legend
            iconType="plainline"
            iconSize={12}
            wrapperStyle={{ fontSize: 10, color: "#6e6e73", paddingTop: 8 }}
            formatter={(value) => <span className="text-slate-500">{value}</span>}
          />
          {referenceLines.map((line) => (
            <ReferenceLine
              key={`${line.label}-${line.y}`}
              y={line.y}
              stroke={line.color ?? "#ff3b30"}
              strokeDasharray="5 4"
              strokeOpacity={0.65}
              label={{
                value: line.label,
                position: line.labelPosition ?? "insideTopRight",
                fill: line.color ?? "#ff3b30",
                fontSize: 9,
              }}
            />
          ))}
          {series.map((item) => (
            <Line
              key={item.key}
              type="monotone"
              dataKey={item.key}
              name={item.label}
              stroke={item.color}
              strokeWidth={2}
              strokeDasharray={item.dashed ? "5 4" : undefined}
              dot={false}
              activeDot={{ r: 3, strokeWidth: 0 }}
              connectNulls={false}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
