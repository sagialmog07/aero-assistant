import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { currentWeekStart, nextWeekStart } from "./weekDates";

const next = nextWeekStart();
const current = currentWeekStart();

function duty(week: string, people: { employee_id: number; name: string }[] = []) {
  return {
    id: 7,
    version: 1,
    job_role: "technician",
    headcount: 2,
    project_number: "P-12",
    start_at: `${week}T09:00:00+02:00`,
    end_at: `${week}T18:00:00+02:00`,
    people,
  };
}

const NO_WARNINGS = {
  week_start: current,
  missing_drivers: [],
  single_drivers: [],
  no_leads: [],
  short_breaks: [],
  vehicles_twice: [],
  not_sent: [],
};

const USERS = {
  users: [
    {
      account_id: 1,
      employee_id: 5,
      first_name: "דנה",
      last_name: "לוי",
      username: "dana",
      blocked: false,
      deactivated: false,
      permission_role: "employee",
    },
  ],
  next_after_id: null,
};

describe("office work on the demand page", () => {
  it("adds a requirement with the default hours 09:00 to 18:00", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${next}/shifts`]: { body: [] },
      "GET /shift-types": { body: [] },
      [`GET /weeks/${next}/office-duties`]: [{ body: [] }, { body: [duty(next)] }],
      "POST /office-duties": { status: 201, body: duty(next) },
    });
    openApp("/weeks/next/demand");

    await userEvent.click((await screen.findAllByRole("button", { name: "דרישת משרד" }))[0]!);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText("משעה")).toHaveValue("09:00");
    expect(within(dialog).getByLabelText("עד שעה")).toHaveValue("18:00");
    await userEvent.type(within(dialog).getByLabelText(/מספר פרויקט/), "P-12");
    await userEvent.click(within(dialog).getByRole("button", { name: "שמירה" }));

    await waitFor(() => expect(sent.some((r) => r.method === "POST")).toBe(true));
    const posted = sent.find((r) => r.method === "POST")!.body as Record<string, unknown>;
    expect(posted).toMatchObject({ job_role: "technician", headcount: 1, project_number: "P-12" });
    expect(await screen.findByText("09:00–18:00")).toBeInTheDocument();
    expect(screen.getByText(/פרויקט P-12/)).toBeInTheDocument();
  });

  it("uses the new name for the page", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${next}/shifts`]: { body: [] },
      "GET /shift-types": { body: [] },
      [`GET /weeks/${next}/office-duties`]: { body: [] },
    });
    openApp("/weeks/next/demand");

    expect(await screen.findByRole("heading", { name: /דרישות מחלקה/ })).toBeInTheDocument();
  });
});

describe("office work in the weekly plan", () => {
  it("shows the office box with who is on it and puts someone there", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${current}/shifts`]: { body: [] },
      [`GET /weeks/${current}/warnings`]: { body: NO_WARNINGS },
      [`GET /weeks/${current}/office-duties`]: [
        { body: [duty(current)] },
        { body: [duty(current, [{ employee_id: 5, name: "דנה לוי" }])] },
      ],
      "GET /users": { body: USERS },
      "POST /office-duties/7/people": { status: 201, body: duty(current) },
    });
    openApp("/weeks/current/plan");

    await userEvent.click(await screen.findByText("רשימה"));
    const box = await screen.findAllByTestId("office-box");
    expect(within(box[0]!).getByText("עובדי משרד")).toBeInTheDocument();
    expect(within(box[0]!).getByText("0/2")).toBeInTheDocument();
    await userEvent.click(within(box[0]!).getByRole("button", { name: "שבץ" }));
    await userEvent.click(await screen.findByRole("button", { name: "דנה לוי" }));

    await waitFor(() => expect(sent.some((r) => r.path === "/office-duties/7/people")).toBe(true));
    expect(sent.find((r) => r.path === "/office-duties/7/people")!.body).toMatchObject({
      employee_id: 5,
      confirm_unavailable: false,
    });
  });

  it("asks before putting someone who is unavailable, and then confirms", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${current}/shifts`]: { body: [] },
      [`GET /weeks/${current}/warnings`]: { body: NO_WARNINGS },
      [`GET /weeks/${current}/office-duties`]: { body: [duty(current)] },
      "GET /users": { body: USERS },
      "POST /office-duties/7/people": [
        { status: 409, body: { code: "needs_confirmation", details: { conflicts: [], short_breaks: [] } } },
        { status: 201, body: duty(current) },
      ],
    });
    openApp("/weeks/current/plan");

    await userEvent.click(await screen.findByText("רשימה"));
    const box = await screen.findAllByTestId("office-box");
    await userEvent.click(within(box[0]!).getByRole("button", { name: "שבץ" }));
    await userEvent.click(await screen.findByRole("button", { name: "דנה לוי" }));
    await userEvent.click(await screen.findByRole("button", { name: "שבץ בכל זאת" }));

    await waitFor(() =>
      expect(sent.filter((r) => r.path === "/office-duties/7/people").map((r) => (r.body as { confirm_unavailable: boolean }).confirm_unavailable)).toEqual([false, true]),
    );
  });
});
