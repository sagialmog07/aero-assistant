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
  platform: "2c",
  site_id: null,
  location: "תל נוף",
  report_at: `${weekStart}T11:00:00+02:00`,
  takeoff_at: `${weekStart}T12:00:00+02:00`,
  landing_at: `${weekStart}T13:00:00+02:00`,
  end_at: `${weekStart}T14:00:00+02:00`,
  joint_mission_id: null,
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

describe("the shift form", () => {
  it("fills the times from the chosen site and saves them", async () => {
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
        platform: "2c",
        site_id: 3,
        operators: 1,
        technicians: 1,
        report_at: after(0),
        takeoff_at: after(3),
        landing_at: after(12),
        end_at: after(15),
      }),
    );
  });
});
