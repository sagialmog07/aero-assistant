import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { currentWeekStart } from "./weekDates";

const weekStart = currentWeekStart();

function shift(lodging: boolean) {
  return {
    id: 20,
    version: 1,
    shift_type_id: null,
    tool_id: 2,
    tool_name: "3B",
    tool_color: "#ffb020",
    sequence_type: "air",
    location: "חצור",
    report_at: `${weekStart}T08:00:00+02:00`,
    takeoff_at: `${weekStart}T09:00:00+02:00`,
    landing_at: `${weekStart}T15:00:00+02:00`,
    end_at: `${weekStart}T16:00:00+02:00`,
    joint_mission_id: null,
    positions: [
      {
        slot_id: 11,
        job_role: "operator",
        position: 1,
        person: { employee_id: 5, first_name: "דנה", last_name: "לוי" },
        missing: false,
        swap_requested: false,
        lodging,
      },
    ],
    vehicles: [],
    cancellation: null,
  };
}

const NO_WARNINGS = {
  week_start: weekStart,
  missing_drivers: [],
  single_drivers: [],
  no_leads: [],
  short_breaks: [],
  vehicles_twice: [],
  not_sent: [],
};

describe("lodging in the weekly plan", () => {
  it("a manager adds a room next to a name, and it shows in parentheses", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: [{ body: [shift(false)] }, { body: [shift(true)] }],
      [`GET /weeks/${weekStart}/warnings`]: { body: NO_WARNINGS },
      "PUT /shifts/20/positions/11/lodging": { body: shift(true) },
    });
    openApp("/weeks/current/plan");

    expect(screen.queryByText("(לינה)")).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "הוסף לינה לדנה לוי" }));

    expect(await screen.findByText("(לינה)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "הסר לינה מדנה לוי" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const put = sent.find((request) => request.method === "PUT");
    expect(put?.body).toEqual({ employee_id: 5, lodging: true });
  });

  it("takes the room back", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: [{ body: [shift(true)] }, { body: [shift(false)] }],
      [`GET /weeks/${weekStart}/warnings`]: { body: NO_WARNINGS },
      "PUT /shifts/20/positions/11/lodging": { body: shift(false) },
    });
    openApp("/weeks/current/plan");

    await userEvent.click(await screen.findByRole("button", { name: "הסר לינה מדנה לוי" }));

    await waitFor(() => expect(screen.queryByText("(לינה)")).not.toBeInTheDocument());
    expect(sent.find((request) => request.method === "PUT")?.body).toEqual({
      employee_id: 5,
      lodging: false,
    });
  });

  it("shows the refusal when the position changed meanwhile", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [shift(false)] },
      [`GET /weeks/${weekStart}/warnings`]: { body: NO_WARNINGS },
      "PUT /shifts/20/positions/11/lodging": { status: 409, body: { code: "stale_data" } },
    });
    openApp("/weeks/current/plan");

    await userEvent.click(await screen.findByRole("button", { name: "הוסף לינה לדנה לוי" }));

    await waitFor(() => expect(screen.queryByText("(לינה)")).not.toBeInTheDocument());
  });
});
