import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import OverviewPage from "@/pages/OverviewPage";
import { makeRobotList } from "@/test/sample";

vi.mock("@/api/client", () => ({
  api: {
    robots: vi.fn(),
  },
}));

describe("OverviewPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders fleet metrics and robot cards", async () => {
    vi.mocked(api.robots).mockResolvedValue(makeRobotList());
    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText("Three-robot operations console")).toBeInTheDocument();
    expect(await screen.findByText("Assembly Arm 01")).toBeInTheDocument();
    expect(screen.getByText("QA Arm 02")).toBeInTheDocument();
    expect(screen.getByText("Needs attention")).toBeInTheDocument();
    expect(
      screen.getByRole("link", {
        name: /Open digital twin for Robot-01, Assembly Arm 01\. Online, Low risk\./,
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("High risk")).toBeInTheDocument();
  });

  it("shows an error with a retry action", async () => {
    vi.mocked(api.robots).mockRejectedValue(new Error("API unreachable in test"));
    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText("Could not load data")).toBeInTheDocument();
    expect(screen.getByText("API unreachable in test")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(api.robots).toHaveBeenCalledTimes(2);
  });
});
