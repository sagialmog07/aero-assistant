import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, openApp, WORKER } from "../test/render";
import { nextWeekStart } from "./weekDates";

const weekStart = nextWeekStart();

const CONSTRAINT = {
  id: 1,
  employee_id: 99,
  start_at: `${weekStart}T10:00:00+02:00`,
  end_at: `${weekStart}T18:00:00+02:00`,
  reason: "חתונה",
  details: null,
  set_by_manager: false,
  replaced_by_owner: false,
  version: 3,
};

const MY_WEEK = {
  employee_id: 99,
  week_start: weekStart,
  deadline: null,
  editable: true,
  submitted: false,
  desired_shifts: 3,
  manager_desired_shifts: null,
  contract_shifts: 3,
  submission_version: null,
  constraints: [CONSTRAINT],
  preferences: [],
  absences: [],
};

function page() {
  const sent = fakeServer({
    "GET /auth/me": { body: WORKER },
    [`GET /me/weeks/${weekStart}`]: { body: MY_WEEK },
    "PUT /constraints/1": { body: CONSTRAINT },
    "POST /preferences": { status: 201, body: {} },
  });
  openApp("/me/weeks/next");
  return sent;
}

/** Pick the 15th of the month shown by the date picker labelled `label`. */
async function pick15(label: RegExp) {
  fireEvent.click(within(screen.getByRole("dialog")).getByLabelText(label));
  const day = await waitFor(() => {
    const found = [...document.querySelectorAll("button")].find((b) => b.textContent === "15");
    expect(found).toBeDefined();
    return found!;
  });
  fireEvent.click(day);
}

describe("forms with dates", () => {
  it("opens an edit with what is saved, and saves it", async () => {
    const sent = page();

    await userEvent.click(await screen.findByRole("button", { name: "ערוך אילוץ" }));
    const form = await screen.findByRole("dialog");
    expect(within(form).getByDisplayValue("חתונה")).toBeInTheDocument();
    await userEvent.click(within(form).getByRole("button", { name: "שמור" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "PUT")?.body).toMatchObject({
        start_at: new Date(CONSTRAINT.start_at).toISOString(),
        end_at: new Date(CONSTRAINT.end_at).toISOString(),
        reason: "חתונה",
        version: 3,
      }),
    );
  });

  it("sends a date chosen in a constraint's picker", async () => {
    const sent = page();

    await userEvent.click(await screen.findByRole("button", { name: "ערוך אילוץ" }));
    const form = await screen.findByRole("dialog");
    await pick15(/סיום/);
    fireEvent.submit(form.querySelector("form")!);

    await waitFor(() => {
      const body = sent.find((request) => request.method === "PUT")?.body as { end_at: string };
      expect(new Date(body.end_at).getDate()).toBe(15);
    });
  });

  it("sends the preferred day chosen in the picker", async () => {
    const sent = page();

    await userEvent.click(await screen.findByRole("button", { name: /הוסף יום/ }));
    await screen.findByRole("dialog");
    await pick15(/^יום/);
    await userEvent.click(screen.getByRole("button", { name: "הוסף" }));

    await waitFor(() => {
      const body = sent.find((request) => request.method === "POST")?.body as { day: string };
      expect(body.day).toMatch(/-15$/);
    });
  });
});
