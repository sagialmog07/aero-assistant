import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { currentWeekStart, nextWeekStart } from "./weekDates";

const weekStart = nextWeekStart();

const SHIFT = {
  id: 10,
  version: 1,
  shift_type_id: null,
  tool_id: 1,
  tool_name: "2C",
  tool_color: "#7c2d12",
  sequence_type: "air",
  location: "תל נוף",
  report_at: `${weekStart}T06:00:00+02:00`,
  takeoff_at: `${weekStart}T07:00:00+02:00`,
  landing_at: `${weekStart}T13:00:00+02:00`,
  end_at: `${weekStart}T14:00:00+02:00`,
  joint_mission_id: null,
  positions: [
    { slot_id: 1, job_role: "operator", position: 1, person: null, missing: true },
    { slot_id: 2, job_role: "technician", position: 1, person: null, missing: true },
  ],
  vehicles: [],
  cancellation: null,
  suggested_cancel_kind: "within_24",
};

describe("WeekDemandPage", () => {
  it("shows shifts grouped by day", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [SHIFT] },
      "GET /shift-types": { body: [] },
    });

    openApp("/weeks/next/demand");

    await waitFor(() => {
      expect(screen.getByText("תל נוף")).toBeInTheDocument();
    });
    expect(screen.getByText(/2C/)).toBeInTheDocument();
  });

  it("opens for the current week too, and asks for that week's shifts", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${currentWeekStart()}/shifts`]: { body: [] },
      "GET /shift-types": { body: [] },
    });

    openApp("/weeks/current/demand");

    expect(await screen.findByRole("heading", { name: /דרישות מחלקה/ })).toBeInTheDocument();
    await waitFor(() =>
      expect(sent.some((r) => r.path === `/weeks/${currentWeekStart()}/shifts`)).toBe(true),
    );
    expect(sent.some((r) => r.path === `/weeks/${nextWeekStart()}/shifts`)).toBe(false);
  });

  it("shows empty state when no shifts", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: { body: [] },
      "GET /shift-types": { body: [] },
    });

    openApp("/weeks/next/demand");

    await waitFor(() => {
      const empties = screen.getAllByText("אין משמרות");
      expect(empties.length).toBeGreaterThan(0);
    });
  });

  it("redirects non-managers to home", async () => {
    fakeServer({
      "GET /auth/me": {
        body: { ...MANAGER, permission_role: "employee" },
      },
      [`GET /weeks/${weekStart}/shifts`]: { body: [] },
    });

    openApp("/weeks/next/demand");

    // The redirect to "/" should render the home page instead
    await waitFor(() => {
      expect(screen.queryByText("דרישות מחלקה")).not.toBeInTheDocument();
    });
  });

  it("cancel shift confirmation dialog opens", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${weekStart}/shifts`]: {
        body: [
          {
            ...SHIFT,
            positions: [
              { slot_id: 1, job_role: "operator", position: 1, person: { employee_id: 5, first_name: "דנה", last_name: "לוי" }, missing: false },
            ],
          },
        ],
      },
      "GET /shift-types": { body: [] },
    });

    openApp("/weeks/next/demand");

    // Wait for shift to load
    await waitFor(() => expect(screen.getByText("תל נוף")).toBeInTheDocument());

    // Click cancel (X button) - shift has a person so cancel is shown
    const cancelBtn = screen.getByRole("button", { name: /בטל משמרת/i });
    await user.click(cancelBtn);

    // The dialog opens with a transition.
    expect(await screen.findByText(/הביטול יפנה את כל העובדים/)).toBeInTheDocument();
  });

  it("sends the kind and the description, and starts from the suggested kind", async () => {
    const user = userEvent.setup();
    const sent = cancelPage();

    await user.click(await screen.findByRole("button", { name: /בטל משמרת/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText("ביטול 24")).toBeChecked();
    await user.click(within(dialog).getByLabelText("אחר"));
    await user.type(within(dialog).getByLabelText(/פירוט/), "הלקוח ביטל");
    await user.click(within(dialog).getByRole("button", { name: "בטל משמרת" }));

    await waitFor(() =>
      expect(sent).toContainEqual(
        expect.objectContaining({
          path: "/shifts/10/cancel",
          query: "?version=1",
          body: { kind: "cancelled", note: "הלקוח ביטל" },
        }),
      ),
    );
  });

  it("cannot cancel without a description, and stops it at 100 letters", async () => {
    const user = userEvent.setup();
    const sent = cancelPage();

    await user.click(await screen.findByRole("button", { name: /בטל משמרת/ }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "בטל משמרת" });
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/פירוט/), "   ");
    expect(confirm).toBeDisabled();

    const note = within(dialog).getByLabelText(/פירוט/);
    await user.clear(note);
    await user.click(note);
    await user.paste("א".repeat(120));
    expect(note).toHaveValue("א".repeat(100));
    expect(within(dialog).getByText("100/100")).toBeInTheDocument();
    expect(sent.some((request) => request.method === "POST")).toBe(false);
  });
});

function cancelPage() {
  const staffed = {
    ...SHIFT,
    positions: [
      { slot_id: 1, job_role: "operator", position: 1, person: { employee_id: 5, first_name: "דנה", last_name: "לוי" }, missing: false },
    ],
  };
  const sent = fakeServer({
    "GET /auth/me": { body: MANAGER },
    [`GET /weeks/${weekStart}/shifts`]: { body: [staffed] },
    "GET /shift-types": { body: [] },
    "POST /shifts/10/cancel": { body: staffed },
  });
  openApp("/weeks/next/demand");
  return sent;
}
