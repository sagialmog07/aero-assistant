import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { currentWeekStart } from "./weekDates";

const weekStart = currentWeekStart();

const DRAFT = {
  id: 31,
  version: 4,
  shift_type_id: null,
  tool_id: 2,
  tool_name: "3B",
  tool_color: "#ffb020",
  sequence_type: "air",
  is_scramble: false,
  is_draft: true,
  location: "נבטים",
  report_at: `${weekStart}T08:00:00+02:00`,
  takeoff_at: `${weekStart}T09:00:00+02:00`,
  landing_at: `${weekStart}T15:00:00+02:00`,
  end_at: `${weekStart}T16:00:00+02:00`,
  joint_mission_id: null,
  positions: [
    { slot_id: 1, job_role: "operator", position: 1, person: null, missing: true },
    { slot_id: 2, job_role: "technician", position: 1, person: null, missing: true },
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

function open(extra: Record<string, { status?: number; body?: unknown }> = {}) {
  const sent = fakeServer({
    "GET /auth/me": { body: MANAGER },
    [`GET /weeks/${weekStart}/shifts`]: { body: [DRAFT] },
    [`GET /weeks/${weekStart}/warnings`]: { body: NO_WARNINGS },
    ...extra,
  });
  openApp("/weeks/current/plan");
  return sent;
}

describe("a draft shift in the weekly plan", () => {
  it("is marked, says only managers see it, and offers the three buttons but no cancel", async () => {
    open();

    expect(await screen.findByText("טיוטה")).toBeInTheDocument();
    expect(screen.getByText(/רק מנהלים רואים אותה/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "הרץ שיבוץ למשמרת 31" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "הוסף לתכנון שבועי" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "הסר" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "בטל משמרת" })).not.toBeInTheDocument();
  });

  it("runs the scheduler on that shift alone and says how many were placed", async () => {
    const sent = open({
      "POST /shifts/31/schedule": {
        status: 201,
        body: { id: 1, filled_count: 1, missing: [{ slot_id: 2 }], not_submitted: [] },
      },
    });

    await userEvent.click(await screen.findByRole("button", { name: "הרץ שיבוץ למשמרת 31" }));

    expect(await screen.findByText("שובצו 1, חסרים 1")).toBeInTheDocument();
    expect(sent.some((r) => r.method === "POST" && r.path === "/shifts/31/schedule")).toBe(true);
  });

  it("adds it to the plan only after the manager confirms, with the version shown", async () => {
    const sent = open({ "POST /shifts/31/confirm": { body: { ...DRAFT, is_draft: false } } });

    await userEvent.click(await screen.findByRole("button", { name: "הוסף לתכנון שבועי" }));
    const dialog = await screen.findByRole("dialog", { name: "הוספה לתכנון השבועי" });
    expect(within(dialog).getByText(/יקבלו הודעה/)).toBeInTheDocument();
    expect(sent.some((r) => r.path === "/shifts/31/confirm")).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "הוסף לתכנון שבועי" }));

    await waitFor(() => expect(sent.some((r) => r.path === "/shifts/31/confirm")).toBe(true));
    expect(sent.find((r) => r.path === "/shifts/31/confirm")!.query).toBe("?version=4");
  });

  it("asks before removing, and says nobody is told", async () => {
    const sent = open({ "DELETE /shifts/31": { status: 204 } });

    await userEvent.click(await screen.findByRole("button", { name: "הסר" }));
    const dialog = await screen.findByRole("dialog", { name: "הסרת משמרת" });
    expect(
      within(dialog).getByText("בטוח/ה שאתה רוצה להסיר משמרת זו? היא תרד ללא הודעת ביטול לעובדים."),
    ).toBeInTheDocument();
    expect(sent.some((r) => r.method === "DELETE")).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "הסר משמרת" }));

    await waitFor(() => expect(sent.some((r) => r.method === "DELETE")).toBe(true));
    expect(sent.find((r) => r.method === "DELETE")!.query).toBe("?version=4");
  });

  it("a shift already in the plan has none of this", async () => {
    open({
      [`GET /weeks/${weekStart}/shifts`]: { body: [{ ...DRAFT, is_draft: false }] },
    });

    expect(await screen.findByText("נבטים")).toBeInTheDocument();
    expect(screen.queryByText("טיוטה")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "הרץ שיבוץ למשמרת 31" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "בטל משמרת" })).toBeInTheDocument();
  });
});
