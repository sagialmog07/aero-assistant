import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { nextWeekStart } from "./weekDates";

const weekStart = nextWeekStart();

const SHIFT = {
  id: 10,
  version: 4,
  shift_type_id: null,
  tool_id: 1,
  tool_name: "2C",
  tool_color: "#7c2d12",
  sequence_type: "air",
  is_scramble: false,
  site_id: null,
  location: "תל נוף",
  report_at: `${weekStart}T11:00:00+02:00`,
  takeoff_at: `${weekStart}T12:00:00+02:00`,
  landing_at: `${weekStart}T13:00:00+02:00`,
  end_at: `${weekStart}T14:00:00+02:00`,
  joint_mission_id: null,
  project_number: null,
  notes: null,
  positions: [
    { slot_id: 1, job_role: "operator", position: 1, person: null, missing: true },
    { slot_id: 2, job_role: "technician", position: 1, person: null, missing: true },
  ],
  vehicles: [],
  cancellation: null,
};

const MAGEN = {
  id: 3,
  version: 1,
  name: "מגן",
  to_takeoff_minutes: 180,
  flight_minutes: 540,
  to_end_minutes: 180,
  retired: false,
};

const DMAX = {
  id: 5,
  version: 1,
  name: "דימקס",
  plate_number: "334",
  license_required: "c1",
  updated_at: null,
  updated_by: null,
};

describe("the shift form", () => {
  it("counts arrival and end from the chosen site and saves them", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [SHIFT] },
      "GET /shift-types": { body: [] },
      "GET /sites": { body: [MAGEN] },
      "PUT /shifts/10": { body: { shifts: [SHIFT], to_ask: [] } },
    });
    openApp("/weeks/next/demand");

    await userEvent.click(await screen.findByRole("button", { name: "ערוך" }));
    const form = await screen.findByRole("dialog");
    expect(within(form).getByDisplayValue("תל נוף")).toBeInTheDocument();
    await userEvent.click(within(form).getByRole("combobox", { name: "אתר" }));
    // `hidden`: in the test browser Mantine's list counts as hidden while it opens.
    await userEvent.click(await screen.findByRole("option", { name: "מגן", hidden: true }));
    await userEvent.click(within(form).getByRole("button", { name: "שמור" }));

    const report = new Date(SHIFT.report_at).getTime();
    const after = (hours: number) => new Date(report + hours * 3_600_000).toISOString();
    await waitFor(() =>
      expect(sent.find((request) => request.method === "PUT")?.body).toEqual({
        version: 4,
        tool_id: 1,
        sequence_type: "air",
        is_scramble: false,
        site_id: 3,
        project_number: "",
        notes: "",
        operators: 1,
        technicians: 1,
        // A saved takeoff and landing stay: arrival is 3 hours before the one, the end
        // 3 hours after the other.
        report_at: after(-2),
        takeoff_at: after(1),
        landing_at: after(2),
        end_at: after(5),
      }),
    );
  });

  it("turns a shift into a scramble shift and lists who is free to ring", async () => {
    const scramble = { ...SHIFT, is_scramble: true, version: 5 };
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [SHIFT] },
      "GET /shift-types": { body: [] },
      "GET /sites": { body: [] },
      "PUT /shifts/10": { body: { shifts: [scramble], to_ask: [] } },
      "GET /shifts/10/free": {
        body: [
          {
            slot_id: 1,
            job_role: "operator",
            position: 1,
            people: [
              { employee_id: 7, first_name: "אביה", last_name: "לוי", shifts_assigned: 1, shifts_wanted: 3, short_break: false },
            ],
          },
        ],
      },
      "POST /shifts/10/positions/1/person": { body: {} },
    });
    openApp("/weeks/next/demand");

    await userEvent.click(await screen.findByRole("button", { name: "ערוך" }));
    const form = await screen.findByRole("dialog");
    await userEvent.click(within(form).getByRole("switch", { name: /משמרת הזנקה/ }));
    await userEvent.click(within(form).getByRole("button", { name: "שמור" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "PUT")?.body).toMatchObject({
        is_scramble: true,
      }),
    );
    const free = await screen.findByRole("dialog", { name: "מי פנוי להזנקה" });
    expect(await within(free).findByText("אביה לוי")).toBeInTheDocument();
    expect(within(free).getByText("1 מתוך 3 משמרות")).toBeInTheDocument();
    await userEvent.click(within(free).getByRole("button", { name: "שבץ" }));
    await waitFor(() =>
      expect(sent).toContainEqual(
        expect.objectContaining({
          method: "POST",
          path: "/shifts/10/positions/1/person",
          body: expect.objectContaining({ employee_id: 7, confirm_short_break: false }),
        }),
      ),
    );
  });

  it("saves the project number, notes and a chosen vehicle with its note", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [SHIFT] },
      "GET /shift-types": { body: [] },
      "GET /sites": { body: [] },
      "GET /vehicles": { body: { vehicles: [DMAX], next_after_id: null } },
      "PUT /shifts/10": { body: { shifts: [SHIFT], to_ask: [] } },
    });
    openApp("/weeks/next/demand");

    // The shift has no vehicle yet, and says so.
    expect(await screen.findByText("רכב לא נבחר")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "ערוך" }));
    const form = await screen.findByRole("dialog");
    await userEvent.type(within(form).getByLabelText("מספר פרויקט"), "277");
    await userEvent.type(within(form).getByLabelText("הערות למשמרת"), "חתימה על ציוד");
    await userEvent.click(within(form).getByRole("button", { name: "הוסף רכב" }));
    await userEvent.click(within(form).getByRole("combobox", { name: "רכב 1" }));
    await userEvent.click(await screen.findByRole("option", { name: /דימקס/, hidden: true }));
    await userEvent.type(within(form).getByLabelText("הערה לרכב 1"), "לחבר קרון");
    await userEvent.click(within(form).getByRole("button", { name: "שמור" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "PUT")?.body).toMatchObject({
        project_number: "277",
        notes: "חתימה על ציוד",
        vehicles: [{ vehicle_id: 5, note: "לחבר קרון" }],
      }),
    );
  });

  it("moves a shift to another tool a manager added", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [SHIFT] },
      "GET /shift-types": { body: [] },
      "GET /sites": { body: [] },
      "GET /tools": { body: [{ id: 3, version: 1, name: "Heron", color: "#1c7ed6", retired: false }] },
      "PUT /shifts/10": { body: { shifts: [SHIFT], to_ask: [] } },
    });
    openApp("/weeks/next/demand");

    await userEvent.click(await screen.findByRole("button", { name: "ערוך" }));
    const form = await screen.findByRole("dialog");
    // The shift's own tool is offered although it is no longer in the list of those in use.
    await waitFor(() => expect(within(form).getByRole("combobox", { name: "כלי" })).toHaveValue("2C"));
    await userEvent.click(within(form).getByRole("combobox", { name: "כלי" }));
    await userEvent.click(await screen.findByRole("option", { name: "Heron", hidden: true }));
    await userEvent.click(within(form).getByRole("button", { name: "שמור" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "PUT")?.body).toMatchObject({ tool_id: 3 }),
    );
  });

  it("saves a ground sequence", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [SHIFT] },
      "GET /shift-types": { body: [] },
      "GET /sites": { body: [] },
      "PUT /shifts/10": { body: { shifts: [SHIFT], to_ask: [] } },
    });
    openApp("/weeks/next/demand");

    await userEvent.click(await screen.findByRole("button", { name: "ערוך" }));
    const form = await screen.findByRole("dialog");
    await userEvent.click(within(form).getByRole("combobox", { name: "סוג רצף" }));
    await userEvent.click(await screen.findByRole("option", { name: "קרקעי", hidden: true }));
    await userEvent.click(within(form).getByRole("button", { name: "שמור" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "PUT")?.body).toMatchObject({
        sequence_type: "ground",
      }),
    );
  });

  it("does not save a vehicle row with no vehicle", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [SHIFT] },
      "GET /shift-types": { body: [] },
      "GET /sites": { body: [] },
      "GET /vehicles": { body: { vehicles: [DMAX], next_after_id: null } },
    });
    openApp("/weeks/next/demand");

    await userEvent.click(await screen.findByRole("button", { name: "ערוך" }));
    const form = await screen.findByRole("dialog");
    await userEvent.click(within(form).getByRole("button", { name: "הוסף רכב" }));
    await userEvent.click(within(form).getByRole("button", { name: "שמור" }));

    expect(await within(form).findByText(/בחרו רכב לכל שורה/)).toBeInTheDocument();
    expect(sent.some((request) => request.method === "PUT")).toBe(false);
  });
});
