import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { currentWeekStart } from "./weekDates";

const weekStart = currentWeekStart();

const MISSING_SHIFT = {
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
    { slot_id: 10, job_role: "operator", position: 1, person: null, missing: true },
    {
      slot_id: 11,
      job_role: "operator",
      position: 2,
      person: { employee_id: 5, first_name: "דנה", last_name: "לוי" },
      missing: false,
    },
  ],
  vehicles: [],
  cancellation: null,
};

const NO_WARNINGS = {
  week_start: weekStart,
  missing_drivers: [],
  single_drivers: [],
  no_leads: [],
  short_breaks: [],
  vehicles_twice: [],
  not_sent: [],
};

describe("WeekPlanPage", () => {
  it("shows assigned person and missing slot", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [MISSING_SHIFT] },
      [`GET /weeks/${weekStart}/warnings`]: { body: NO_WARNINGS },
    });

    openApp("/weeks/current/plan");

    await waitFor(() => {
      expect(screen.getByText("דנה לוי")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /חסר/i })).toBeInTheDocument();
  });

  it("shows the run scheduler button", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [] },
      [`GET /weeks/${weekStart}/warnings`]: { body: NO_WARNINGS },
    });

    openApp("/weeks/current/plan");

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /הרץ שיבוץ/i })).toBeInTheDocument();
    });
  });

  it("remove dialog opens when clicking remove", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [MISSING_SHIFT] },
      [`GET /weeks/${weekStart}/warnings`]: { body: NO_WARNINGS },
    });

    openApp("/weeks/current/plan");

    await waitFor(() => expect(screen.getByText("דנה לוי")).toBeInTheDocument());

    const [removeBtn] = screen.getAllByRole("button", { name: /הסר מהמשמרת/i });
    await user.click(removeBtn!);

    expect(screen.getByText(/האם להסיר/)).toBeInTheDocument();
  });

  it("shows warnings panel when warnings exist", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [MISSING_SHIFT] },
      [`GET /weeks/${weekStart}/warnings`]: {
        body: {
          ...NO_WARNINGS,
          not_sent: [
            {
              shift_id: 20,
              person: { employee_id: 7, first_name: "אבי", last_name: "כהן" },
            },
          ],
        },
      },
    });

    openApp("/weeks/current/plan");

    await waitFor(() => {
      expect(screen.getByText("אזהרות")).toBeInTheDocument();
    });
  });
});

describe("below contract", () => {
  const entry = {
    person: { employee_id: 7, first_name: "אבי", last_name: "כהן" },
    held: 2,
    contract: 4,
    asked: 4,
    reason: "no_position_left",
    assignment_ids: [31, 32],
    approval: null,
  };
  const ticked = { ...entry, approval: { approved_by: entry.person, approved_at: weekStart } };
  const replies = {
    "GET /auth/me": { body: MANAGER },
    [`GET /weeks/${weekStart}/shifts`]: { body: [] },
    [`GET /weeks/${weekStart}/warnings`]: { body: NO_WARNINGS },
  };

  it("lists the person with the reason, and a tick sends what was shown", async () => {
    const user = userEvent.setup();
    const sent = fakeServer({
      ...replies,
      [`GET /weeks/${weekStart}/shortfalls`]: [
        { body: { week_start: weekStart, people: [entry] } },
        { body: { week_start: weekStart, people: [ticked] } },
      ],
      [`PUT /weeks/${weekStart}/shortfalls/7/approval`]: { status: 204 },
    });

    openApp("/weeks/current/plan");

    const box = await screen.findByRole("checkbox", { name: /אבי כהן: 2 מתוך 4/ });
    expect(screen.getByText("לא נשארה עמדה מתאימה")).toBeInTheDocument();
    await user.click(box);

    await waitFor(() => expect(screen.getByText("אושרו 1/1")).toBeInTheDocument());
    expect(sent.find((request) => request.method === "PUT")?.body).toEqual({
      contract: 4,
      assignment_ids: [31, 32],
    });
  });

  it("does not let the week be published while someone is not ticked", async () => {
    const user = userEvent.setup();
    fakeServer({
      ...replies,
      [`GET /weeks/${weekStart}/shortfalls`]: { body: { week_start: weekStart, people: [entry] } },
    });

    openApp("/weeks/current/plan");

    await screen.findByRole("checkbox", { name: /אבי כהן/ });
    await user.click(screen.getByRole("button", { name: "שלח פרסום" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/עוד לא אושרו: 1/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "שלח פרסום" })).toBeDisabled();
  });
});
