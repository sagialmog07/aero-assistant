import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeServer, MANAGER, openApp, WORKER } from "../../test/render";

const WEEK = "2027-01-10";

const RECAP = {
  week_start: WEEK,
  flight_minutes_by_platform: [
    { key: "2C", color: "#7c2d12", value: 210 },
    { key: "3B", color: "#ffb020", value: 90 },
  ],
  shifts_by_project: [
    { key: "", color: null, value: 2 },
    { key: "P1", color: null, value: 1 },
  ],
  shifts_by_platform: [
    { key: "2C", color: "#7c2d12", value: 2 },
    { key: "3B", color: "#ffb020", value: 1 },
  ],
  shifts_out: 3,
  cancelled: [
    { shift_id: 41, day: "2027-01-14", tool_name: "2C", kind: "within_12", note: "מזג אוויר" },
  ],
  scrambles: [{ shift_id: 42, day: "2027-01-13", tool_name: "3B", project_number: null }],
  lodging: [{ employee_name: "דנה לוי", day: "2027-01-12", site: "חצור" }],
  top_shift_managers: [{ name: "דנה לוי", value: 1440 }],
  top_operators: [],
  top_technicians: [{ name: "טל לוי", value: 480 }],
  top_flight_hours: [{ name: "דנה לוי", value: 240 }],
  top_takeoffs: [{ name: "דנה לוי", value: 2 }],
  top_landings: [{ name: "נועה לוי", value: 2 }],
  office: [
    {
      day: "2027-01-11",
      job_role: "technician",
      headcount: 2,
      project_number: "P7",
      start_at: "2027-01-11T09:00:00+02:00",
      end_at: "2027-01-11T18:00:00+02:00",
      people: ["טל לוי"],
    },
  ],
};

afterEach(() => vi.restoreAllMocks());

describe("the weekly recap", () => {
  it("shows the donuts with numbers and percent, and the total under each", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${WEEK}/recap`]: { body: RECAP },
    });
    openApp(`/weeks/${WEEK}/recap`);

    expect(await screen.findByText("שעות טיסה לפי כלי")).toBeInTheDocument();
    // 210 minutes of 300 is 70%, shown as 3:30 hours.
    expect(screen.getByText("3:30 (70%)")).toBeInTheDocument();
    expect(screen.getByText("סה״כ שעות: 5:00")).toBeInTheDocument();
    expect(screen.getAllByText("סה״כ משמרות: 3")).toHaveLength(2);
    expect(screen.getAllByText("ללא פרויקט").length).toBeGreaterThan(0);
    // The project donut and the platform donut both have a part of 2 out of 3.
    expect(screen.getAllByText("2 (67%)")).toHaveLength(2);
  });

  it("lists cancellations, scrambles, rooms, the top three and office work", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${WEEK}/recap`]: { body: RECAP },
    });
    openApp(`/weeks/${WEEK}/recap`);

    expect(await screen.findByText("משמרות שיצאו: 3")).toBeInTheDocument();
    const cancelled = screen.getByText("משמרות שבוטלו (1)").parentElement!;
    expect(within(cancelled).getByText("ביטול 12")).toBeInTheDocument();
    expect(within(cancelled).getByText("מזג אוויר")).toBeInTheDocument();
    expect(within(cancelled).getByText("14.1")).toBeInTheDocument();
    expect(screen.getByText("משמרות שהוקפצו (1)")).toBeInTheDocument();
    expect(screen.getByText("חצור")).toBeInTheDocument();
    expect(screen.getByText("24:00")).toBeInTheDocument(); // the shift manager's 1440 minutes
    expect(screen.getByText("אין נתונים")).toBeInTheDocument(); // the operators list is empty
    expect(screen.getByText("פיצ׳ר להמשך")).toBeInTheDocument();
    expect(screen.getByText("טל לוי (1/2)", { exact: false })).toBeInTheDocument();
  });

  it("prints with the download button", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => {});
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${WEEK}/recap`]: { body: RECAP },
    });
    openApp(`/weeks/${WEEK}/recap`);

    await userEvent.click(await screen.findByRole("button", { name: "הורד כ-PDF" }));

    expect(print).toHaveBeenCalledOnce();
  });

  it("sends a worker away without asking the server", async () => {
    const sent = fakeServer({ "GET /auth/me": { body: WORKER } });
    openApp(`/weeks/${WEEK}/recap`);

    await waitFor(() => expect(screen.queryByText(/סיכום שבועי/)).not.toBeInTheDocument());
    expect(sent.some((r) => r.path.endsWith("/recap"))).toBe(false);
  });
});
