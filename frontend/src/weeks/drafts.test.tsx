import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { currentWeekStart } from "./weekDates";

const weekStart = currentWeekStart();
const BASE = `/weeks/${weekStart}`;
const person = (employee_id: number, first_name: string) => ({
  employee_id,
  first_name,
  last_name: "לוי",
});
const DRAFT = {
  id: 5,
  week_start: weekStart,
  name: "תכנית א",
  note: "בלי לילות",
  created_by: person(1, "רונית"),
  created_at: `${weekStart}T07:00:00+02:00`,
};
const PREVIEW = {
  draft_id: 5,
  name: DRAFT.name,
  fingerprint: "a".repeat(64),
  placements: [
    { shift_id: 20, slot_id: 10, job_role: "operator", position: 1, person: person(2, "אבי"), changed: true },
  ],
  missing: [{ shift_id: 20, slot_id: 12, job_role: "technician", position: 1 }],
  removed: [{ shift_id: 20, job_role: "operator", position: 1, person: person(3, "בן") }],
  blocked: [
    { shift_id: 20, job_role: "technician", position: 1, person: person(4, "גל"), reason: "overlap" },
  ],
  unavailable: [
    {
      shift_id: 20,
      person: person(2, "אבי"),
      kind: "constraint",
      start_at: `${weekStart}T08:00:00+02:00`,
      end_at: `${weekStart}T16:00:00+02:00`,
    },
  ],
  short_breaks: [],
  below_contract: [],
  priorities_total: 0,
  priorities_met: 0,
  unmet_priority_ids: [],
  missing_drivers: [],
  preferred_days_met: 0,
};

const SERVER = {
  "GET /auth/me": { body: MANAGER },
  [`GET ${BASE}/shifts`]: { body: [] },
  [`GET ${BASE}/drafts`]: { body: { drafts: [DRAFT] } },
};

async function openDrafts() {
  openApp("/weeks/current/plan");
  await userEvent.click(await screen.findByRole("button", { name: "טיוטות" }));
  return screen.findByRole("dialog");
}

describe("saved drafts", () => {
  it("saves the roster under a name with a note", async () => {
    const sent = fakeServer({ ...SERVER, [`POST ${BASE}/drafts`]: { status: 201, body: DRAFT } });
    const dialog = await openDrafts();

    await userEvent.type(within(dialog).getByLabelText(/שם הטיוטה/), "תכנית א");
    await userEvent.click(within(dialog).getByRole("button", { name: "שמירה" }));

    expect(await within(dialog).findByText('נשמרה הטיוטה "תכנית א"')).toBeInTheDocument();
    expect(sent.find((r) => r.method === "POST")?.body).toEqual({
      name: "תכנית א",
      note: null,
      option: null,
    });
  });

  it("shows what applying would do, and applies only after confirming", async () => {
    const sent = fakeServer({
      ...SERVER,
      [`POST ${BASE}/drafts/preview`]: { body: { previews: [PREVIEW] } },
      [`POST ${BASE}/drafts/5/apply`]: { body: { added: 1, removed: 1 } },
    });
    const dialog = await openDrafts();

    await userEvent.click(await within(dialog).findByRole("checkbox", { name: "תכנית א" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "הצגת הטיוטה שנבחרה" }));
    const card = await within(dialog).findByRole("article", { name: "טיוטה תכנית א" });
    expect(within(card).getByText(/יוסר: בן לוי/)).toBeInTheDocument();
    expect(within(card).getByText(/כבר במשמרת חופפת/)).toBeInTheDocument();
    const apply = within(card).getByRole("button", { name: "החל את הטיוטה תכנית א" });
    expect(apply).toBeDisabled();

    await userEvent.click(
      within(card).getByRole("checkbox", { name: "לשבץ למרות אילוץ או היעדרות" }),
    );
    await userEvent.click(apply);

    expect(await within(dialog).findByText(/הטיוטה הוחלה/)).toBeInTheDocument();
    expect(sent.find((r) => r.path.endsWith("/apply"))?.body).toEqual({
      fingerprint: PREVIEW.fingerprint,
      confirm_unavailable: true,
      confirm_short_break: false,
      worker_agreed: false,
    });
  });

  it("deletes only after a second press", async () => {
    const sent = fakeServer({ ...SERVER, [`DELETE ${BASE}/drafts/5`]: { status: 204 } });
    const dialog = await openDrafts();

    await userEvent.click(await within(dialog).findByRole("button", { name: "מחיקת תכנית א" }));
    expect(sent.some((r) => r.method === "DELETE")).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "למחוק" }));

    await waitFor(() => expect(sent.some((r) => r.method === "DELETE")).toBe(true));
  });
});
