import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { textOn } from "./shiftText";
import { nextWeekStart } from "./weekDates";

const weekStart = nextWeekStart();

const NIGHT = {
  id: 30,
  version: 1,
  shift_type_id: null,
  tool_id: 1,
  tool_name: "2C",
  tool_color: "#7c2d12",
  sequence_type: "ground",
  site_id: 3,
  location: "מגן",
  project_number: "277",
  notes: "חתימה על ציוד",
  report_at: `${weekStart}T11:00:00+02:00`,
  takeoff_at: `${weekStart}T14:00:00+02:00`,
  landing_at: `${weekStart}T23:00:00+02:00`,
  // The next morning: Sunday's week begins on the day before this.
  end_at: new Date(Date.parse(`${weekStart}T11:00:00+02:00`) + 15 * 3_600_000).toISOString(),
  joint_mission_id: null,
  positions: [
    { slot_id: 4, job_role: "technician", position: 1, person: null, missing: true },
    {
      slot_id: 2,
      job_role: "operator",
      position: 2,
      person: { employee_id: 8, first_name: "תמיר", last_name: "כץ" },
      missing: false,
    },
    {
      slot_id: 1,
      job_role: "operator",
      position: 1,
      person: { employee_id: 7, first_name: "אביה", last_name: "לוי" },
      missing: false,
    },
  ],
  vehicles: [
    {
      id: 1,
      license_required: "c1",
      vehicle_id: 5,
      vehicle_name: "דימקס קרון",
      note: "לחבר קרון הפעלה",
    },
  ],
  cancellation: null,
};

const CANCELLED = {
  ...NIGHT,
  id: 31,
  location: "חצור",
  positions: NIGHT.positions.map((p) => ({ ...p, person: null, missing: false })),
  cancellation: {
    cancelled_at: `${weekStart}T00:00:00+02:00`,
    notice_minutes: 1200,
    label: "within_24",
    workers: [{ employee_id: 7, first_name: "אביה", last_name: "לוי", job_role: "operator", position: 1 }],
  },
};

function page(shifts: unknown[] = [NIGHT]) {
  const sent = fakeServer({
    "GET /auth/me": { body: MANAGER },
    [`GET /weeks/${weekStart}/shifts`]: { body: shifts },
    "GET /users": { body: { users: [], next_after_id: null } },
    "POST /shifts/31/hide": { status: 204 },
  });
  openApp("/weeks/next/plan");
  return sent;
}

afterEach(() => localStorage.clear());

describe("the week as columns", () => {
  it("lists a shift's column in the order of the department's sheet", async () => {
    page();
    await userEvent.click(await screen.findByText("עמודות"));

    const column = await screen.findByRole("article", { name: /2C מגן/ });
    const text = column.textContent ?? "";
    const order = [
      "רצף קרקעי",
      "מס״ד 30",
      "אביה לוי",
      "תמיר כץ",
      "מוביל טכני",
      "הגעה למשרד11:00",
      "המראה14:00",
      "נחיתה23:00",
      "סיום02:00",
      "סה״כ שעות15:00",
      "אתרמגן",
      "דימקס קרון",
      "לחבר קרון הפעלה",
      "פרויקט277",
      "חתימה על ציוד",
    ].map((part) => text.indexOf(part));
    expect(order).not.toContain(-1);
    expect(order).toEqual([...order].sort((a, b) => a - b));
  });

  it("heads a column in the tool's color, with text that reads on it", () => {
    expect([textOn("#7c2d12"), textOn("#ffb020")]).toEqual(["white", "black"]);
    expect([textOn("#000000"), textOn("#ffffff")]).toEqual(["white", "black"]);
  });

  it("is remembered on this device", async () => {
    localStorage.setItem("week-view", "columns");
    page();

    expect(await screen.findByRole("article", { name: /2C מגן/ })).toBeInTheDocument();
  });

  it("marks a cancelled shift in red, with who was on it struck through", async () => {
    localStorage.setItem("week-view", "columns");
    page([NIGHT, CANCELLED]);

    const column = await screen.findByRole("article", { name: /2C חצור/ });
    expect(within(column).getByText("ביטול 24")).toBeInTheDocument();
    expect(within(column).getByText("אביה לוי")).toHaveStyle({ textDecoration: "line-through" });
    expect(within(column).queryByRole("button", { name: "חסר" })).not.toBeInTheDocument();
  });

  it("lets the manager take a cancelled shift off the week", async () => {
    localStorage.setItem("week-view", "columns");
    const sent = page([NIGHT, CANCELLED]);

    const column = await screen.findByRole("article", { name: /2C חצור/ });
    await userEvent.click(within(column).getByRole("button", { name: "הורד מהשבועית" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "הורד מהשבועית" }));

    await waitFor(() =>
      expect(sent).toContainEqual(
        expect.objectContaining({ method: "POST", path: "/shifts/31/hide", query: "?version=1" }),
      ),
    );
  });

  it("opens assignment from a missing place", async () => {
    localStorage.setItem("week-view", "columns");
    page();

    const column = await screen.findByRole("article", { name: /2C מגן/ });
    await userEvent.click(within(column).getByRole("button", { name: "חסר" }));

    await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());
  });
});
