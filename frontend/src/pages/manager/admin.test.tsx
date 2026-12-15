import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp, WORKER } from "../../test/render";

const SIGNUP = {
  account_id: 10,
  username: "newuser",
  first_name: "יוסי",
  last_name: "לוי",
  work_email: "yosi@example.com",
};

const USER = {
  account_id: 1,
  employee_id: 1,
  username: "dana",
  first_name: "דנה",
  last_name: "כהן",
  permission_role: "employee",
  blocked: false,
  deactivated: false,
};

const BLOCKED_USER = { ...USER, account_id: 2, username: "blocked", first_name: "חסום", blocked: true };

const SHIFT_TYPE = {
  id: 1,
  name: "נץ",
  tool_id: 1,
  tool_name: "2C",
  tool_color: "#7c2d12",
  operators_required: 2,
  technicians_required: 1,
  version: 1,
};

const AUDIT_ENTRY = {
  id: 1,
  at: "2026-06-01T10:00:00Z",
  actor_id: 1,
  actor_name: "רונית כהן",
  action: "approve_signup",
  subject_type: "employee",
  subject_id: 10,
  subject_name: "יוסי לוי",
  before: null,
  after: null,
};

describe("SignupsPage", () => {
  it("redirects non-manager to home", async () => {
    fakeServer({ "GET /auth/me": { body: WORKER } });
    openApp("/signups");
    await waitFor(() => expect(screen.queryByText("בקשות הרשמה")).not.toBeInTheDocument());
  });

  it("shows pending signups", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /signups": { body: { signups: [SIGNUP], next_after_id: null } },
      "POST /auth/signup-places": { body: { limit: 20, used: 5 } },
    });

    openApp("/signups");

    await waitFor(() => {
      expect(screen.getByText("יוסי לוי")).toBeInTheDocument();
    });
    expect(screen.getByText("newuser")).toBeInTheDocument();
  });

  it("shows markup in a name as text, never runs it (security checklist, point 11)", async () => {
    const script = '<img src=x onerror="window.hacked=1">';
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /signups": { body: { signups: [{ ...SIGNUP, first_name: script }], next_after_id: null } },
      "POST /auth/signup-places": { body: { limit: 20, used: 5 } },
    });

    openApp("/signups");

    expect(await screen.findByText(`${script} לוי`)).toBeInTheDocument();
    expect(document.querySelector("img[src='x']")).toBeNull();
    expect((window as { hacked?: number }).hacked).toBeUndefined();
  });

  it("empty state shows message", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /signups": { body: { signups: [], next_after_id: null } },
      "POST /auth/signup-places": { body: { limit: 20, used: 0 } },
    });

    openApp("/signups");

    await waitFor(() => {
      expect(screen.getByText("אין בקשות ממתינות")).toBeInTheDocument();
    });
  });

  it("approve modal opens with correct user", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /signups": { body: { signups: [SIGNUP], next_after_id: null } },
      "POST /auth/signup-places": { body: { limit: 20, used: 5 } },
    });

    openApp("/signups");

    await waitFor(() => expect(screen.getByText("יוסי לוי")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /טפל בבקשה/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /אישור הרשמה/i })).toBeInTheDocument();
      expect(screen.getAllByText(/yosi@example.com/).length).toBeGreaterThan(0);
    });
  });
});

describe("UsersPage", () => {
  it("redirects non-manager to home", async () => {
    fakeServer({ "GET /auth/me": { body: WORKER } });
    openApp("/users");
    await waitFor(() => expect(screen.queryByText("משתמשים")).not.toBeInTheDocument());
  });

  it("shows users list", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /users": { body: { users: [USER, BLOCKED_USER], next_after_id: null } },
    });

    openApp("/users");

    await waitFor(() => {
      expect(screen.getByText("דנה כהן")).toBeInTheDocument();
    });
    expect(screen.getByText("חסום כהן")).toBeInTheDocument();
    expect(screen.getByText("חסום")).toBeInTheDocument();
  });

  it("block button opens confirmation modal", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /users": { body: { users: [USER], next_after_id: null } },
    });

    openApp("/users");

    await waitFor(() => expect(screen.getByText("דנה כהן")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /חסום \/ בטל פעילות/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /פעולות על דנה כהן/i })).toBeInTheDocument();
    });
  });
});

describe("ShiftTypesPage", () => {
  it("redirects non-manager to home", async () => {
    fakeServer({ "GET /auth/me": { body: WORKER } });
    openApp("/shift-types");
    await waitFor(() => expect(screen.queryByText("סוגי משמרות")).not.toBeInTheDocument());
  });

  it("shows shift types list", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /shift-types": { body: [SHIFT_TYPE] },
    });

    openApp("/shift-types");

    await waitFor(() => {
      expect(screen.getByText("נץ")).toBeInTheDocument();
    });
    expect(screen.getByText(/2 מפעילים/)).toBeInTheDocument();
  });

  it("adds a type with a chosen tool", async () => {
    const user = userEvent.setup();
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /shift-types": { body: [] },
      "GET /tools": { body: [{ id: 3, version: 1, name: "Heron", color: "#1c7ed6", retired: false }] },
      "POST /shift-types": { status: 201, body: SHIFT_TYPE },
    });
    openApp("/shift-types");

    await user.click(await screen.findByRole("button", { name: "סוג חדש" }));
    const form = await screen.findByRole("dialog");
    await user.type(within(form).getByLabelText(/^שם/), "בוקר");
    await user.click(within(form).getByRole("combobox", { name: "כלי" }));
    await user.click(await screen.findByRole("option", { name: "Heron", hidden: true }));
    await user.click(within(form).getByRole("button", { name: "הוסף" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "POST")?.body).toEqual({
        name: "בוקר",
        tool_id: 3,
        operators_required: 1,
        technicians_required: 1,
      }),
    );
  });

  it("add button opens modal", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /shift-types": { body: [] },
    });

    openApp("/shift-types");

    await waitFor(() => expect(screen.getByRole("button", { name: /סוג חדש/i })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /סוג חדש/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /סוג משמרת חדש/i })).toBeInTheDocument();
    });
  });

  it("delete button opens confirmation", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /shift-types": { body: [SHIFT_TYPE] },
    });

    openApp("/shift-types");

    await waitFor(() => expect(screen.getByText("נץ")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /מחק סוג משמרת/i }));

    await waitFor(() => {
      expect(screen.getByText(/האם למחוק/i)).toBeInTheDocument();
    });
  });
});

describe("AuditLogPage", () => {
  it("redirects non-manager to home", async () => {
    fakeServer({ "GET /auth/me": { body: WORKER } });
    openApp("/audit-log");
    await waitFor(() => expect(screen.queryByText("יומן פעולות")).not.toBeInTheDocument());
  });

  it("shows audit entries", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /audit-log": { body: { entries: [AUDIT_ENTRY], next_older_than_id: null } },
    });

    openApp("/audit-log");

    await waitFor(() => {
      expect(screen.getByText("יוסי לוי")).toBeInTheDocument();
    });
    expect(screen.getByText("רונית כהן")).toBeInTheDocument();
  });

  it("empty state shows message", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /audit-log": { body: { entries: [], next_older_than_id: null } },
    });

    openApp("/audit-log");

    await waitFor(() => {
      expect(screen.getByText("אין רשומות")).toBeInTheDocument();
    });
  });
});

describe("LoginRecordsPage", () => {
  it("redirects non-manager to home", async () => {
    fakeServer({ "GET /auth/me": { body: WORKER } });
    openApp("/login-records");
    await waitFor(() => expect(screen.queryByText("כניסות למערכת")).not.toBeInTheDocument());
  });

  it("shows how each attempt ended", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /login-records": {
        body: {
          entries: [
            { id: 2, at: "2026-06-01T10:00:00Z", username: "dana", outcome: "wrong_password", user_agent: "Safari" },
            { id: 1, at: "2026-06-01T09:00:00Z", username: null, outcome: "unknown_user", user_agent: null },
          ],
          next_older_than_id: null,
        },
      },
    });

    openApp("/login-records");

    await waitFor(() => expect(screen.getByText("סיסמה שגויה")).toBeInTheDocument());
    expect(screen.getByText("dana")).toBeInTheDocument();
    expect(screen.getByText("שם משתמש לא קיים")).toBeInTheDocument();
  });

  it("empty state shows message", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /login-records": { body: { entries: [], next_older_than_id: null } },
    });

    openApp("/login-records");

    await waitFor(() => expect(screen.getByText("אין רשומות")).toBeInTheDocument());
  });
});
