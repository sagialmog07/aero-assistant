import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { messages } from "../api/messages";
import { fakeServer, MANAGER, openApp, WORKER } from "../test/render";

describe("logging in", () => {
  it("sends a visitor who is not logged in to the login screen", async () => {
    fakeServer({ "GET /auth/me": { status: 401, body: { code: "not_logged_in" } } });

    const { router } = openApp("/profile");

    expect(await screen.findByRole("heading", { name: "Aero-Assistant." })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");
  });

  it("shows a wrong password in Hebrew", async () => {
    const sent = fakeServer({
      "POST /auth/login": { status: 401, body: { code: "invalid_credentials" } },
    });
    openApp("/login");

    await userEvent.type(screen.getByLabelText(/שם משתמש/), "dana");
    await userEvent.type(screen.getByLabelText(/סיסמה/), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "כניסה" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(messages.invalid_credentials!);
    expect(sent[0]).toEqual({
      method: "POST",
      path: "/auth/login",
      query: "",
      body: { username: "dana", password: "wrong" },
    });
  });

  it("writes the username and password left to right", async () => {
    // So a name or password with symbols shows in the order it is typed.
    fakeServer({});
    openApp("/login");

    const username = await screen.findByLabelText(/שם משתמש/);
    // The field takes its direction from the closest element that names one.
    expect(username.closest("[dir]")).toHaveAttribute("dir", "ltr");
    expect(screen.getByLabelText(/סיסמה/).closest("[dir]")).toHaveAttribute("dir", "ltr");
  });

  it("opens the app after a good password", async () => {
    fakeServer({
      "POST /auth/login": { body: { must_change_password: false } },
      "GET /auth/me": { body: WORKER },
    });
    const { router } = openApp("/login");

    await userEvent.type(screen.getByLabelText(/שם משתמש/), "dana");
    await userEvent.type(screen.getByLabelText(/סיסמה/), "Correct-horse");
    await userEvent.click(screen.getByRole("button", { name: "כניסה" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/"));
    expect(await screen.findByText(/דנה כהן/)).toBeInTheDocument();
  });

  it("sends a temporary password to the change screen", async () => {
    fakeServer({ "GET /auth/me": { status: 403, body: { code: "password_change_required" } } });

    const { router } = openApp("/");

    expect(await screen.findByRole("heading", { name: "החלפת סיסמה" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/change-password");
  });
});

describe("the side menu", () => {
  it("shows a manager the management screens", async () => {
    fakeServer({ "GET /auth/me": { body: MANAGER } });
    openApp("/");

    const menu = await screen.findByRole("navigation", { name: "תפריט ראשי" });
    await userEvent.click(within(menu).getByText("ניהול"));

    expect(within(menu).getByRole("link", { name: "בקשות הרשמה" })).toBeInTheDocument();
  });

  it("hides them from a worker", async () => {
    fakeServer({ "GET /auth/me": { body: WORKER } });
    openApp("/");

    const menu = await screen.findByRole("navigation", { name: "תפריט ראשי" });
    await userEvent.click(within(menu).getByText("שבוע נוכחי"));
    await userEvent.click(within(menu).getByText("שבוע הבא"));

    expect(within(menu).queryByText("ניהול")).toBeNull();
    expect(within(menu).queryByRole("link", { name: "בקשות הרשמה" })).toBeNull();
    expect(within(menu).getAllByRole("link", { name: "האילוצים שלי" })).toHaveLength(2);
  });

  it("keeps a group closed until its orange title is clicked, and closes it again", async () => {
    fakeServer({ "GET /auth/me": { body: MANAGER } });
    openApp("/");
    const menu = await screen.findByRole("navigation", { name: "תפריט ראשי" });

    expect(within(menu).queryByRole("link", { name: "רכבים" })).toBeNull();
    await userEvent.click(within(menu).getByText("כלים נוספים"));
    expect(within(menu).getByRole("link", { name: "רכבים" })).toBeInTheDocument();

    await userEvent.click(within(menu).getByText("כלים נוספים"));
    await waitFor(() => expect(within(menu).queryByRole("link", { name: "רכבים" })).toBeNull());
  });

  it("opens the group of the screen being shown", async () => {
    fakeServer({ "GET /auth/me": { body: MANAGER }, "GET /calendar": { body: { events: [], absences: [] } } });
    openApp("/calendar");
    const menu = await screen.findByRole("navigation", { name: "תפריט ראשי" });

    expect(within(menu).getByRole("link", { name: "לוח שנה" })).toBeInTheDocument();
    expect(within(menu).queryByRole("link", { name: "בקשות הרשמה" })).toBeNull();
  });
});

describe("logging out", () => {
  it("ends the session and goes back to the login screen", async () => {
    const sent = fakeServer({
      "GET /auth/me": [{ body: WORKER }, { status: 401, body: { code: "not_logged_in" } }],
      "POST /auth/logout": { status: 204 },
    });
    const { router, queryClient } = openApp("/");

    await userEvent.click(await screen.findByRole("button", { name: "התנתקות" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
    expect(sent.map((request) => `${request.method} ${request.path}`)).toContain(
      "POST /auth/logout",
    );
    expect(queryClient.getQueryData(["me"])).toBeUndefined();
  });
});

describe("my profile", () => {
  it("shows the details and logs out another device", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /me/profile": {
        body: {
          first_name: "דנה",
          last_name: "כהן",
          work_email: "dana@example.com",
          permission_role: "employee",
          driver_license: "c1",
          shifts_per_week: 4,
          is_operator: true,
          is_technician: false,
          certifications: [{ tool_id: 1, tool_name: "2C", job_role: "operator" }],
          is_shift_manager: true,
          is_technical_lead: false,
        },
      },
      "GET /auth/devices": {
        body: [
          {
            id: 7,
            browser: "Safari",
            system: "iPhone",
            logged_in_at: "2027-01-01T10:00:00+02:00",
            last_used_at: "2027-01-02T10:00:00+02:00",
            this_device: false,
          },
          {
            id: 8,
            browser: "Chrome",
            system: "Mac",
            logged_in_at: "2027-01-03T10:00:00+02:00",
            last_used_at: "2027-01-03T11:00:00+02:00",
            this_device: true,
          },
        ],
      },
      "POST /auth/devices/7/logout": { status: 204 },
      "GET /agents": { body: [] },
    });
    openApp("/profile");

    expect(await screen.findByText("מנהל משמרת")).toBeInTheDocument();
    expect(screen.getByText("המכשיר הזה")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "ניתוק" }));

    await waitFor(() =>
      expect(sent.some((request) => request.path === "/auth/devices/7/logout")).toBe(true),
    );
  });
});
