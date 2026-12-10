import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp, WORKER } from "../test/render";
import { currentWeekStart, nextWeekStart } from "./weekDates";

const weekStart = currentWeekStart();

const CONSTRAINT = {
  id: 1,
  employee_id: 2,
  start_at: `${weekStart}T10:00:00+02:00`,
  end_at: `${weekStart}T18:00:00+02:00`,
  reason: "חתונה",
  details: null,
  set_by_manager: false,
  replaced_by_owner: false,
  version: 1,
};

const PREFERENCE = {
  id: 10,
  employee_id: 2,
  day: weekStart,
  note: null,
  set_by_manager: false,
  replaced_by_owner: false,
  version: 1,
};

const WEEK_STATUS = {
  week_start: weekStart,
  deadline: null,
  deadline_version: null,
  submitted_count: 1,
  expected_count: 2,
  employees: [
    {
      employee_id: 2,
      first_name: "דנה",
      last_name: "לוי",
      submitted: true,
      desired_shifts: 3,
      open_days: { weekdays: 4, weekend: 1 },
    },
    {
      employee_id: 3,
      first_name: "אבי",
      last_name: "כהן",
      submitted: false,
      desired_shifts: 2,
      open_days: { weekdays: 5, weekend: 2 },
    },
  ],
};

const EMP_WEEK = {
  employee_id: 2,
  week_start: weekStart,
  deadline: null,
  editable: true,
  submitted: true,
  desired_shifts: 3,
  manager_desired_shifts: null,
  contract_shifts: 3,
  submission_version: 1,
  constraints: [CONSTRAINT],
  preferences: [PREFERENCE],
  absences: [],
};

const MY_WEEK = {
  ...EMP_WEEK,
  employee_id: 99,
};

describe("WeekConstraintsPage (manager)", () => {
  it("shows submission status table", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/status`]: { body: WEEK_STATUS },
    });

    openApp(`/weeks/current/constraints`);

    await waitFor(() => {
      expect(screen.getByText("דנה לוי")).toBeInTheDocument();
      expect(screen.getByText("אבי כהן")).toBeInTheDocument();
    });
    expect(screen.getByText("שלחו 1/2 עובדים")).toBeInTheDocument();
  });

  it("lists who limits staffing most", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/status`]: { body: WEEK_STATUS },
      [`GET /weeks/${weekStart}/limiting-employees`]: {
        body: [
          {
            employee_id: 4,
            first_name: "נועה",
            last_name: "בר",
            blocked_positions: 6,
            open_days: { weekdays: 1, weekend: 0 },
          },
        ],
      },
    });

    openApp(`/weeks/current/constraints`);

    const link = await screen.findByRole("link", { name: "נועה בר" });
    expect(link.getAttribute("href")).toBe("/weeks/current/constraints/4");
    const row = link.closest("tr")!;
    expect(row).toHaveTextContent("6");
    expect(row).toHaveTextContent("1 / 0");
  });

  it("says when nobody limits staffing", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/status`]: { body: WEEK_STATUS },
      [`GET /weeks/${weekStart}/limiting-employees`]: { body: [] },
    });

    openApp(`/weeks/current/constraints`);

    expect(
      await screen.findByText("אין אילוצים שחוסמים עמדות במשמרות השבוע"),
    ).toBeInTheDocument();
  });

  it("redirects non-manager to home", async () => {
    fakeServer({
      "GET /auth/me": { body: WORKER },
      [`GET /weeks/${weekStart}/status`]: { body: WEEK_STATUS },
    });

    openApp(`/weeks/current/constraints`);

    await waitFor(() => {
      expect(screen.queryByText("אילוצי עובדים")).not.toBeInTheDocument();
    });
  });
});

describe("EmployeeConstraintsPage (manager)", () => {
  it("shows employee constraints and preferences", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /employees/2/weeks/${weekStart}`]: { body: EMP_WEEK },
    });

    openApp(`/weeks/current/constraints/2`);

    await waitFor(() => {
      expect(screen.getByText("חתונה")).toBeInTheDocument();
    });
    expect(screen.getByText(/ראשון/)).toBeInTheDocument();
  });

  it("delete constraint opens confirmation dialog", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /employees/2/weeks/${weekStart}`]: { body: EMP_WEEK },
    });

    openApp(`/weeks/current/constraints/2`);

    await waitFor(() => expect(screen.getByText("חתונה")).toBeInTheDocument());

    const [deleteBtn] = screen.getAllByRole("button", { name: /מחק אילוץ/i });
    await user.click(deleteBtn!);

    // The dialog appears after its opening animation starts.
    expect(await screen.findByText(/האם למחוק את האילוץ/i)).toBeInTheDocument();
  });
});

describe("EmployeeConstraintsPage title and shift number", () => {
  const status = {
    week_start: weekStart,
    deadline: null,
    deadline_version: null,
    submitted_count: 1,
    expected_count: 1,
    employees: [
      {
        employee_id: 2,
        first_name: "נועה",
        last_name: "לוי",
        submitted: true,
        desired_shifts: 3,
        open_days: { weekdays: 4, weekend: 2 },
      },
    ],
  };
  const open = (week: object) => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /employees/2/weeks/${weekStart}`]: { body: week },
      [`GET /weeks/${weekStart}/status`]: { body: status },
      [`PUT /employees/2/weeks/${weekStart}/desired-shifts`]: { body: week },
    });
    openApp(`/weeks/current/constraints/2`);
    return sent;
  };
  const saved = (sent: ReturnType<typeof fakeServer>) =>
    sent.find((request) => request.method === "PUT")?.body;

  it("names the employee", async () => {
    open(EMP_WEEK);

    expect(await screen.findByRole("heading", { name: /נועה לוי/ })).toBeInTheDocument();
  });

  it("shows the saved number, so setting without typing changes nothing", async () => {
    const user = userEvent.setup();
    const sent = open({ ...EMP_WEEK, desired_shifts: 3, manager_desired_shifts: null });

    expect(await screen.findByDisplayValue("3")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "קבע" }));

    await waitFor(() => expect(saved(sent)).toEqual({ count: 3, version: 1 }));
  });

  it("prefers the manager's own number, and sends what is typed over it", async () => {
    const user = userEvent.setup();
    const sent = open({ ...EMP_WEEK, desired_shifts: 3, manager_desired_shifts: 2 });

    const field = await screen.findByDisplayValue("2");
    await user.clear(field);
    await user.type(field, "5");
    await user.click(screen.getByRole("button", { name: "קבע" }));

    await waitFor(() => expect(saved(sent)).toEqual({ count: 5, version: 1 }));
  });
});

describe("MyWeekPage (employee)", () => {
  it("offers a general manager no shift number", async () => {
    const nextWeek = nextWeekStart();
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /me/weeks/${nextWeek}`]: {
        body: { ...MY_WEEK, week_start: nextWeek, general_manager: true },
      },
    });

    openApp(`/me/weeks/next`);

    expect(await screen.findByText('מנהל כללי משובץ רק ידנית, או בעדיפות "עובד במשמרת"')).toBeInTheDocument();
    expect(screen.queryByText("מספר משמרות רצוי")).not.toBeInTheDocument();
  });

  it("shows a number a manager entered, and sends it unchanged on save", async () => {
    const user = userEvent.setup();
    const nextWeek = nextWeekStart();
    const week = {
      ...MY_WEEK,
      week_start: nextWeek,
      desired_shifts: null,
      manager_desired_shifts: 2,
    };
    const sent = fakeServer({
      "GET /auth/me": { body: WORKER },
      [`GET /me/weeks/${nextWeek}`]: { body: week },
      [`PUT /me/weeks/${nextWeek}/desired-shifts`]: { body: week },
    });

    openApp(`/me/weeks/next`);

    await waitFor(() => expect(screen.getByDisplayValue("2")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "שמור" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "PUT")?.body).toEqual({
        count: 2,
        version: 1,
      }),
    );
  });

  it("shows constraints and preferences for the employee", async () => {
    fakeServer({
      "GET /auth/me": { body: WORKER },
      [`GET /me/weeks/${weekStart}`]: { body: MY_WEEK },
    });

    openApp(`/me/weeks/current`);

    await waitFor(() => {
      expect(screen.getByText("חתונה")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /שלח שוב|שלח לרכזת/i })).toBeInTheDocument();
  });

  it("shows deadline alert when deadline is set", async () => {
    fakeServer({
      "GET /auth/me": { body: WORKER },
      [`GET /me/weeks/${weekStart}`]: {
        body: {
          ...MY_WEEK,
          deadline: `${weekStart}T20:00:00+02:00`,
        },
      },
    });

    openApp(`/me/weeks/current`);

    await waitFor(() => {
      expect(screen.getByText(/מועד אחרון לשליחה/i)).toBeInTheDocument();
    });
  });

  it("add constraint button opens modal", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: WORKER },
      [`GET /me/weeks/${weekStart}`]: { body: MY_WEEK },
    });

    openApp(`/me/weeks/current`);

    await waitFor(() => expect(screen.getByText("חתונה")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /הוסף אילוץ/i }));

    await waitFor(() => {
      expect(screen.getByText("הוספת אילוץ")).toBeInTheDocument();
    });
  });

  it("delete constraint opens confirmation dialog", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: WORKER },
      [`GET /me/weeks/${weekStart}`]: { body: MY_WEEK },
    });

    openApp(`/me/weeks/current`);

    await waitFor(() => expect(screen.getByText("חתונה")).toBeInTheDocument());

    const [deleteBtn] = screen.getAllByRole("button", { name: /מחק אילוץ/i });
    await user.click(deleteBtn!);

    await waitFor(() => {
      expect(screen.getByText(/האם למחוק/i)).toBeInTheDocument();
    });
  });
});

describe("hardest days to staff", () => {
  const day = {
    day: weekStart,
    level: "short",
    positions: 3,
    free_people: 5,
    kinds: [
      { job_role: "operator", tool_id: 1, tool_name: "2C", lead: true, level: "short", positions: 1, free_people: 0 },
      { job_role: "operator", tool_id: 1, tool_name: "2C", lead: false, level: "ok", positions: 2, free_people: 5 },
    ],
  };

  it("marks the day and names only the kinds of position that are hard", async () => {
    fakeServer({
      "GET /auth/me": { body: WORKER },
      [`GET /me/weeks/${weekStart}`]: { body: MY_WEEK },
      [`GET /me/weeks/${weekStart}/needed-days`]: { body: { week_start: weekStart, days: [day] } },
    });

    openApp(`/me/weeks/current`);

    expect(await screen.findByText("ימים שקשה לאייש")).toBeInTheDocument();
    expect(screen.getByText("עמדות: 3, פנויים: 5")).toBeInTheDocument();
    expect(screen.getByText(/מנהל משמרת 2C: עמדות: 1, פנויים: 0/)).toBeInTheDocument();
    expect(screen.queryByText(/מפעילים 2C/)).not.toBeInTheDocument();
  });

  it("is not asked for once the week can no longer be edited", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: WORKER },
      [`GET /me/weeks/${weekStart}`]: { body: { ...MY_WEEK, editable: false } },
    });

    openApp(`/me/weeks/current`);

    await waitFor(() => expect(screen.getByText("חתונה")).toBeInTheDocument());
    expect(sent.some((request) => request.path.endsWith("/needed-days"))).toBe(false);
  });
});
