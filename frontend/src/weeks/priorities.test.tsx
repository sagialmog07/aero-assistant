import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { currentWeekStart } from "./weekDates";

const weekStart = currentWeekStart();
const PRIORITIES = `/weeks/${weekStart}/priorities`;

const SHIFT = {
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
  positions: [],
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

const AVIV = { employee_id: 7, first_name: "אביב", last_name: "כהן" };
const USERS = {
  users: [
    { ...AVIV, account_id: 3, username: "aviv", permission_role: "employee", blocked: false, deactivated: false },
    {
      employee_id: 8,
      first_name: "עזב",
      last_name: "מזמן",
      account_id: 4,
      username: "gone",
      permission_role: "employee",
      blocked: false,
      deactivated: true,
    },
  ],
  next_after_id: null,
};

function priority(fields: Record<string, unknown>) {
  return {
    id: 1,
    kind: "not_days_in_a_row",
    person: AVIV,
    shift: null,
    day: null,
    certification_tool_id: null,
    certification_name: null,
    count: null,
    met: true,
    reason: null,
    created_by: { employee_id: 1, first_name: "רונית", last_name: "כהן" },
    created_at: `${weekStart}T08:00:00+02:00`,
    ...fields,
  };
}

const ON_SHIFT = priority({
  id: 9,
  kind: "person_on_shift",
  shift: { shift_id: 20, location: "חצור", tool_name: "3B", report_at: SHIFT.report_at, end_at: SHIFT.end_at },
  met: false,
  reason: "at_their_number",
});

type Reply = { status?: number; body?: unknown };

/** The planning screen's server. `lists` are what the priorities list answers, in turn. */
function page(lists: unknown[][], more: Record<string, Reply> = {}) {
  return fakeServer({
    "GET /auth/me": { body: MANAGER },
    [`GET /weeks/${weekStart}/shifts`]: { body: [SHIFT] },
    [`GET /weeks/${weekStart}/warnings`]: { body: NO_WARNINGS },
    "GET /users": { body: USERS },
    "GET /tools": { body: [{ id: 2, version: 1, name: "3B", color: "#ffb020", retired: false }] },
    [`GET ${PRIORITIES}`]: lists.map((priorities) => ({ body: { week_start: weekStart, priorities } })),
    ...more,
  });
}

// Options are looked up with `hidden: true`: in the test browser, Mantine's list counts as
// hidden while it animates open, though it can be clicked.
async function choose(label: string, option: string | RegExp) {
  const user = userEvent.setup();
  const dialog = screen.getByRole("dialog");
  await user.click(within(dialog).getByLabelText(label));
  await user.click(await screen.findByRole("option", { name: option, hidden: true }));
}

describe("weekly priorities on the planning screen", () => {
  it("lists each priority as a sentence, with whether it is met and why not", async () => {
    page([[ON_SHIFT, priority({ id: 2 })]]);

    openApp("/weeks/current/plan");

    expect(await screen.findByText(/^אביב כהן במשמרת .* 08:00 · חצור · 3B$/)).toBeInTheDocument();
    expect(screen.getByText("אביב כהן לא יומיים ברצף")).toBeInTheDocument();
    expect(screen.getByText("כבר הגיע לכמות המשמרות שביקש")).toBeInTheDocument();
    expect(screen.getByText("מתקיימות 1/2")).toBeInTheDocument();
    expect(screen.getByText("לא מתקיימת")).toBeInTheDocument();
    expect(screen.getByText("מתקיימת")).toBeInTheDocument();
  });

  it("says so when there are none", async () => {
    page([[]]);

    openApp("/weeks/current/plan");

    expect(await screen.findByText(/אין עדיפויות לשבוע/)).toBeInTheDocument();
  });

  it("adds a person on a shift, choosing from the week's shifts and active people", async () => {
    const user = userEvent.setup();
    const sent = page(
      [[], [ON_SHIFT]],
      { [`POST ${PRIORITIES}`]: { status: 201, body: ON_SHIFT } },
    );
    openApp("/weeks/current/plan");

    await user.click(await screen.findByRole("button", { name: "הוספת עדיפות" }));
    await user.click(within(screen.getByRole("dialog")).getByLabelText("עובד"));
    expect(screen.queryByRole("option", { name: "עזב מזמן", hidden: true })).not.toBeInTheDocument();
    await user.click(await screen.findByRole("option", { name: "אביב כהן", hidden: true }));
    await choose("משמרת", /08:00 · חצור · 3B/);
    await user.click(screen.getByRole("button", { name: "הוספה" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(sent.find((request) => request.method === "POST")?.body).toEqual({
      kind: "person_on_shift",
      employee_id: 7,
      shift_id: 20,
    });
    expect(await screen.findByText("כבר הגיע לכמות המשמרות שביקש")).toBeInTheDocument();
  });

  it("adds certified people on a shift with the count", async () => {
    const user = userEvent.setup();
    const sent = page([[]], { [`POST ${PRIORITIES}`]: { status: 201, body: priority({}) } });
    openApp("/weeks/current/plan");

    await user.click(await screen.findByRole("button", { name: "הוספת עדיפות" }));
    await choose("סוג", "מוסמכים במשמרת");
    expect(within(screen.getByRole("dialog")).queryByLabelText("עובד")).not.toBeInTheDocument();
    await choose("משמרת", /08:00 · חצור · 3B/);
    const count = within(screen.getByRole("dialog")).getByLabelText("לפחות");
    await user.clear(count);
    await user.type(count, "2");
    await user.click(screen.getByRole("button", { name: "הוספה" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "POST")?.body).toEqual({
        kind: "certified_on_shift",
        shift_id: 20,
        certification_tool_id: 2,
        count: 2,
      }),
    );
  });

  it("adds a person not on a day", async () => {
    const user = userEvent.setup();
    const sent = page([[]], { [`POST ${PRIORITIES}`]: { status: 201, body: priority({}) } });
    openApp("/weeks/current/plan");

    await user.click(await screen.findByRole("button", { name: "הוספת עדיפות" }));
    await choose("סוג", "עובד לא ביום");
    await choose("עובד", "אביב כהן");
    await choose("יום", /^ראשון,/);
    await user.click(screen.getByRole("button", { name: "הוספה" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "POST")?.body).toEqual({
        kind: "person_not_on_day",
        employee_id: 7,
        day: weekStart,
      }),
    );
  });

  it("shows a refusal in Hebrew and keeps the form open", async () => {
    const user = userEvent.setup();
    page([[]], { [`POST ${PRIORITIES}`]: { status: 409, body: { code: "duplicate_priority" } } });
    openApp("/weeks/current/plan");

    await user.click(await screen.findByRole("button", { name: "הוספת עדיפות" }));
    await choose("סוג", "לא יומיים ברצף");
    await choose("עובד", "אביב כהן");
    await user.click(screen.getByRole("button", { name: "הוספה" }));

    expect(await screen.findByText("העדיפות הזאת כבר קיימת לשבוע")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("deletes one", async () => {
    const user = userEvent.setup();
    const sent = page(
      [[priority({})], []],
      { [`DELETE ${PRIORITIES}/1`]: { status: 204 } },
    );
    openApp("/weeks/current/plan");

    await user.click(await screen.findByRole("button", { name: "מחיקת אביב כהן לא יומיים ברצף" }));

    expect(await screen.findByText(/אין עדיפויות לשבוע/)).toBeInTheDocument();
    expect(sent.some((request) => request.method === "DELETE" && request.path === `${PRIORITIES}/1`)).toBe(true);
  });
});

