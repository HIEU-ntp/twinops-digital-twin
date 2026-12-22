import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import SimulationPage from "@/pages/SimulationPage";
import { makeRobotList } from "@/test/sample";
import type { SimulationStatus } from "@/types";

vi.mock("@/api/client", () => ({
  api: {
    robots: vi.fn(),
    simulationStatus: vi.fn(),
    startSimulation: vi.fn(),
    pauseSimulation: vi.fn(),
    resetSimulation: vi.fn(),
    triggerAnomaly: vi.fn(),
  },
}));

const status: SimulationStatus = {
  running: true,
  paused: false,
  available: true,
  provider: "mock",
  provider_kind: "mock",
  seed: 7,
  interval_seconds: 5,
  anchor_at: "2026-10-28T18:00:00Z",
  last_tick_at: "2026-10-29T18:00:00Z",
  last_assessment_at: "2026-10-29T18:00:00Z",
  telemetry_rows: 3333,
  manual_events: [],
  scenarios: [
    {
      key: "tracking_error_spike",
      label: "Tracking error spike",
      description: "Temporary joint tracking error.",
    },
  ],
  anomaly_threshold: 62,
  risk_medium_threshold: 30,
  risk_high_threshold: 60,
  message: "Simulation active.",
};

describe("SimulationPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.robots).mockResolvedValue(makeRobotList());
    vi.mocked(api.simulationStatus).mockResolvedValue(status);
    vi.mocked(api.resetSimulation).mockResolvedValue({
      status,
      message: "Demo data reset and reseeded.",
    });
  });

  it("shows status and requires confirmation before reset", async () => {
    render(
      <MemoryRouter>
        <SimulationPage />
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: "Simulator controls" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reset demo data" }));
    expect(api.resetSimulation).not.toHaveBeenCalled();
    expect(screen.getByText("Erase generated data and reseed?")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm reset" }));
    await waitFor(() => {
      expect(api.resetSimulation).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText("Demo data reset and reseeded.")).toBeInTheDocument();
  });

  it("disables controls for an external provider", async () => {
    vi.mocked(api.simulationStatus).mockResolvedValue({
      ...status,
      available: false,
      provider: "external",
      provider_kind: "external",
      message: "Simulation controls are unavailable for the external provider.",
    });
    render(
      <MemoryRouter>
        <SimulationPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText("External provider selected")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reset demo data" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Trigger anomaly" })).toBeDisabled();
  });
});
