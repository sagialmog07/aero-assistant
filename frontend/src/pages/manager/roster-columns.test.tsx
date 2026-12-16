import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import { fakeServer, openApp, WORKER } from "../../test/render";
import { nextWeekStart } from "../../weeks/weekDates";

const weekStart = nextWeekStart();

const SHIFT = {
  id: 30,
  version: 1,
  shift_type_id: null,
  tool_id: 2,
  tool_name: "3B",
  tool_color: "#ffb020",
  sequence_type: "air",
  site_id: null,
  location: "חצור",
  project_number: "277",
  notes: "חתימה על ציוד",
  report_at: `${weekStart}T11:00:00+02:00`,
  takeoff_at: `${weekStart}T12:00:00+02:00`,
  landing_at: `${weekStart}T15:00:00+02:00`,
  end_at: `${weekStart}T16:00:00+02:00`,
  joint_mission_id: null,
  positions: [
    {
      slot_id: 1,
      job_role: "operator",
      position: 1,
      person: { employee_id: WORKER.employee_id, first_name: "דנה", last_name: "לוי" },
      missing: false,
    },
    { slot_id: 2, job_role: "technician", position: 1, person: null, missing: true },
  ],
  vehicles: [
    { id: 1, license_required: "c1", vehicle_id: 5, vehicle_name: "דימקס", note: "לחבר קרון" },
  ],
  cancellation: null,
};

function page() {
  fakeServer({
    "GET /auth/me": { body: WORKER },
    [`GET /weeks/${weekStart}/publication`]: {
      body: { week_start: weekStart, published_at: `${weekStart}T08:00:00+02:00`, version: 1 },
    },
    [`GET /weeks/${weekStart}/public-shifts`]: { body: [SHIFT] },
  });
  openApp("/weeks/next/roster");
}

afterEach(() => localStorage.clear());

describe("the published week for employees", () => {
  it("keeps the top bar the same width in both views, so it does not jump", async () => {
    page();
    const bar = (await screen.findByRole("radiogroup", { name: "תצוגה" })).closest("[data-bar]");
    expect(bar).not.toBeNull();
    const width = (bar as HTMLElement).style.maxWidth;

    await userEvent.click(screen.getByText("עמודות"));

    const after = screen.getByRole("radiogroup", { name: "תצוגה" }).closest("[data-bar]");
    expect((after as HTMLElement).style.maxWidth).toBe(width);
    expect(width).not.toBe("");
  });

  it("lists vehicles, project and notes", async () => {
    page();

    expect(await screen.findByText("רכבים: דימקס (לחבר קרון)")).toBeInTheDocument();
    expect(screen.getByText("פרויקט: 277")).toBeInTheDocument();
    expect(screen.getByText("הערות: חתימה על ציוד")).toBeInTheDocument();
  });

  it("shows the columns for reading only, with the employee's own place marked", async () => {
    page();
    await userEvent.click(await screen.findByText("עמודות"));

    const column = await screen.findByRole("article", { name: /3B חצור/ });
    expect(within(column).getByText("דנה לוי").closest("[data-own]")).not.toBeNull();
    expect(within(column).getByText("חסר")).toBeInTheDocument();
    expect(within(column).queryByRole("button")).not.toBeInTheDocument();
    expect(within(column).getByText("לחבר קרון")).toBeInTheDocument();
  });
});
