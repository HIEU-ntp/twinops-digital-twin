import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import AlertsPage from "@/pages/AlertsPage";
import { makeRobotList } from "@/test/sample";
import type { Alert } from "@/types";

vi.mock("@/api/client", () => ({
  api: {
    robots: vi.fn(),
    alerts: vi.fn(),
    acknowledgeAlert: vi.fn(),
    resolveAlert: vi.fn(),
  },
}));

const alert: Alert = {
  id: 17,
  robot_id: "Robot-02",
  severity: "critical",
  source: "assessment",
  title: "High maintenance risk",
  message: "Robot-02 crossed the high-risk prioritization threshold.",
  status: "open",
  triggered_at: "2026-10-29T18:00:00Z",
  acknowledged_at: null,
  resolved_at: null,
  note: null,
};

describe("AlertsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.robots).mockResolvedValue(makeRobotList());
    vi.mocked(api.alerts).mockResolvedValue({
      items: [alert],
      total: 1,
      limit: 25,
      offset: 0,
    });
  });

  it("renders alerts and acknowledges an open event", async () => {
    vi.mocked(api.acknowledgeAlert).mockResolvedValue({
      ...alert,
      status: "acknowledged",
      acknowledged_at: "2026-10-29T18:05:00Z",
    });
    render(
      <MemoryRouter>
        <AlertsPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText("High maintenance risk")).toBeInTheDocument();
    expect(screen.getByText("1 alert matches the current filters")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Acknowledge alert 17" }));
    await waitFor(() => {
      expect(api.acknowledgeAlert).toHaveBeenCalledWith(17);
    });
    await waitFor(() => {
      expect(api.alerts).toHaveBeenCalledTimes(2);
    });
  });

  it("refetches when a severity filter is selected", async () => {
    render(
      <MemoryRouter>
        <AlertsPage />
      </MemoryRouter>,
    );

    await screen.findByText("High maintenance risk");
    await userEvent.selectOptions(screen.getByLabelText("Severity"), "critical");
    await waitFor(() => {
      expect(api.alerts).toHaveBeenLastCalledWith(
        expect.objectContaining({ severity: "critical", limit: 25, offset: 0 }),
      );
    });
  });
});
