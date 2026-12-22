import { describe, expect, it } from "vitest";
import {
  alertStatusClasses,
  formatSignalValue,
  healthTone,
  riskTone,
  severityClasses,
} from "@/lib/format";
import { telemetryChartData } from "@/components/SeriesChart";
import type { TelemetryPoint } from "@/types";

describe("formatting helpers", () => {
  it("maps risk categories to distinct accessible tones", () => {
    expect(riskTone("Low").label).toBe("Low risk");
    expect(riskTone("Medium").text).toContain("amber");
    expect(riskTone("High").text).toContain("rose");
    expect(riskTone("Unknown").label).toBe("Unknown risk");
    expect(healthTone(80).label).toBe("Low risk");
    expect(healthTone(55).label).toBe("Medium risk");
    expect(healthTone(20).label).toBe("High risk");
  });

  it("formats percentage signals and missing values safely", () => {
    expect(formatSignalValue(0.856, "%")).toBe("85.6%");
    expect(formatSignalValue(48.2, "°C")).toBe("48.2 °C");
    expect(formatSignalValue(null, "A")).toBe("—");
    expect(formatSignalValue(undefined, "mm/s")).toBe("—");
  });

  it("keeps alert severity and status styles distinguishable", () => {
    expect(severityClasses("critical")).toContain("rose");
    expect(severityClasses("warning")).toContain("amber");
    expect(severityClasses("info")).toContain("sky");
    expect(alertStatusClasses("resolved")).toContain("emerald");
  });
});

describe("telemetry chart data", () => {
  it("aligns timestamps and applies series scale factors", () => {
    const point = {
      timestamp: "2026-10-29T18:00:00Z",
      j1: 10,
      connection_ok_ratio: 0.9,
    } as unknown as TelemetryPoint;
    const data = telemetryChartData([point], [
      { key: "j1", label: "J1", color: "#fff" },
      { key: "connection_ok_ratio", label: "Connection", color: "#fff", scale: 100 },
      { key: "temperature_c", label: "Temp", color: "#fff" },
    ]);
    expect(data).toHaveLength(1);
    expect(data[0].time).toBe(Date.parse("2026-10-29T18:00:00Z"));
    expect(data[0].j1).toBe(10);
    expect(data[0].connection_ok_ratio).toBe(90);
    expect(data[0].temperature_c).toBeNull();
  });
});
