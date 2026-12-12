import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp, WORKER } from "../../test/render";
import { formatTime } from "../../weeks/shiftText";
import { currentWeekStart, nextWeekStart } from "../../weeks/weekDates";

const week = currentWeekStart();
const SHIFT = {
  id: 20,
  version: 1,
  shift_type_id: null,
  tool_id: 2,
  tool_name: "3B",
  tool_color: "#ffb020",
  sequence_type: "air",
  location: "חצור",
  report_at: `${week}T08:00:00+02:00`,
  takeoff_at: `${week}T09:00:00+02:00`,
  landing_at: `${week}T15:00:00+02:00`,
  end_at: `${week}T16:00:00+02:00`,
  joint_mission_id: null,
  positions: [{ slot_id: 10, job_role: "operator", position: 1, person: null, missing: true }],
  vehicles: [],
  cancellation: null,
};

describe("home screen", () => {
  it("shows a manager this week's grid, what is missing and who sent", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${week}/shifts`]: { body: [SHIFT] },
      [`GET /weeks/${nextWeekStart()}/status`]: {
        body: {
          week_start: nextWeekStart(),
          deadline: null,
          deadline_version: null,
          expected_count: 12,
          submitted_count: 11,
          employees: [],
        },
      },
    });

    openApp("/");

    expect(await screen.findByText("עמדות חסרות: 1")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "לשבוע הבא שלחו 11/12" })).toBeInTheDocument();
    // Shown in Israel time, whatever zone the machine running the test is in.
    const report = formatTime(SHIFT.report_at);
    expect(screen.getByText(new RegExp(`התייצבות ${report} · המראה`))).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /^שבוע נוכחי:/ })).toBeInTheDocument();
  });

  it("shows a worker their coming shifts only", async () => {
    const mine = {
      shift_id: 1,
      tool_id: 1,
      tool_name: "2C",
      tool_color: "#7c2d12",
      sequence_type: "air",
      location: "רמון",
      report_at: "2099-06-01T08:00:00+03:00",
      takeoff_at: "2099-06-01T09:00:00+03:00",
      landing_at: "2099-06-01T15:00:00+03:00",
      end_at: "2099-06-01T16:00:00+03:00",
      job_role: "technician",
      position: 1,
    };
    const past = { ...mine, shift_id: 2, location: "ישן", end_at: "2020-01-01T10:00:00+02:00" };
    fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /me/assignments": { body: { shifts: [mine, past], next_before: null } },
    });

    openApp("/");

    expect(await screen.findByText(/רמון · מוביל טכני/)).toBeInTheDocument();
    expect(screen.queryByText(/ישן/)).not.toBeInTheDocument();
  });
});
