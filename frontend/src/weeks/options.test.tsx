import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { currentWeekStart } from "./weekDates";

const weekStart = currentWeekStart();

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
  positions: [{ slot_id: 10, job_role: "operator", position: 1, person: null, missing: true }],
  vehicles: [],
  cancellation: null,
};

const person = (employee_id: number, first_name: string) => ({
  employee_id,
  first_name,
  last_name: "לוי",
});

const option = (seed: number, name: string) => ({
  seed,
  fingerprint: String(seed).repeat(64),
  timed_out: false,
  placements: [
    { shift_id: 20, slot_id: 10, job_role: "operator", position: 1, person: person(seed, name) },
  ],
  missing: [
    { shift_id: 20, slot_id: 12, job_role: "technician", position: 1, reason: "no_candidate", options: [] },
  ],
  below_contract: [{ person: person(9, "נועה"), held: 1, contract: 3, reason: "no_position_left" }],
  priorities_total: 0,
  priorities_met: 0,
  unmet_priority_ids: [],
  missing_drivers: [],
  preferred_days_met: 0,
  explanation: [
    { kind: "missing", count: 1, total: 2 },
    { kind: "below_contract", count: 1, total: 0 },
    { kind: "differs_from_first", count: seed - 1, total: 0 },
  ],
});

const OPTIONS = { week_start: weekStart, options: [option(1, "אבי"), option(2, "בן")], not_submitted: [] };
const RUN = {
  id: 1,
  week_start: weekStart,
  seed: 2,
  algorithm: "greedy",
  ran_by_id: 1,
  ran_at: `${weekStart}T07:00:00+02:00`,
  filled_count: 1,
  timed_out: false,
  missing: [],
  not_submitted: [],
};

const replies = {
  "GET /auth/me": { body: MANAGER },
  [`GET /weeks/${weekStart}/shifts`]: { body: [SHIFT] },
};

async function compute() {
  openApp("/weeks/current/plan");
  await userEvent.click(await screen.findByRole("button", { name: "הרץ שיבוץ" }));
  await userEvent.click(await screen.findByRole("button", { name: "חשב אפשרויות" }));
  return screen.findByRole("article", { name: "אפשרות 2" });
}

describe("roster options", () => {
  it("are shown side by side, and applying sends back the chosen one", async () => {
    const sent = fakeServer({
      ...replies,
      [`POST /weeks/${weekStart}/options`]: { body: OPTIONS },
      [`POST /weeks/${weekStart}/options/apply`]: { status: 201, body: RUN },
    });

    const second = await compute();

    expect(within(second).getByText("מנהל משמרת: בן לוי")).toHaveAttribute("data-differs");
    expect(within(second).getByText("מוביל טכני: חסר")).toBeInTheDocument();
    expect(within(second).getByText("נועה לוי (1/3)")).toBeInTheDocument();
    expect(
      within(second).getByText(
        "עמדה אחת מתוך 2 נשארת חסרה. אדם אחד מתחת לחוזה. שיבוץ אחד שונה מאפשרות 1.",
      ),
    ).toBeInTheDocument();
    await userEvent.click(within(second).getByRole("button", { name: "החל את אפשרות 2" }));

    expect(await screen.findByText("שובצו 1 עמדות")).toBeInTheDocument();
    const applied = sent.find((request) => request.path.endsWith("/apply"));
    expect(applied?.body).toEqual({ seed: 2, fingerprint: "2".repeat(64) });
  });

  it("can be computed again when the week changed since", async () => {
    const sent = fakeServer({
      ...replies,
      [`POST /weeks/${weekStart}/options`]: [{ body: OPTIONS }, { body: OPTIONS }],
      [`POST /weeks/${weekStart}/options/apply`]: { status: 409, body: { code: "option_outdated" } },
    });

    const second = await compute();
    await userEvent.click(within(second).getByRole("button", { name: "החל את אפשרות 2" }));

    expect(await screen.findByText(/הנתונים השתנו/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "חשב מחדש" }));
    await waitFor(() => expect(screen.queryByText(/הנתונים השתנו/)).not.toBeInTheDocument());
    expect(sent.filter((request) => request.path.endsWith("/options"))).toHaveLength(2);
  });

  it("say so when there is nothing to fill", async () => {
    fakeServer({
      ...replies,
      [`POST /weeks/${weekStart}/options`]: { body: { ...OPTIONS, options: [] } },
    });
    openApp("/weeks/current/plan");

    await userEvent.click(await screen.findByRole("button", { name: "הרץ שיבוץ" }));
    await userEvent.click(await screen.findByRole("button", { name: "חשב אפשרויות" }));

    expect(await screen.findByText("אין עמדות פנויות לשיבוץ")).toBeInTheDocument();
  });
});
