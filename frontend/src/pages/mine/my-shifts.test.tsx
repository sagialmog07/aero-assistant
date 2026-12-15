import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import { fakeServer, openApp, WORKER } from "../../test/render";
import { nextWeekStart } from "../../weeks/weekDates";

const weekStart = nextWeekStart();

const shift = (id: number, location: string, employeeId: number, name: string) => ({
  id,
  version: 1,
  shift_type_id: null,
  tool_id: 2,
  tool_name: "3B",
  tool_color: "#ffb020",
  sequence_type: "air",
  site_id: null,
  location,
  project_number: null,
  notes: null,
  report_at: `${weekStart}T11:00:00+02:00`,
  takeoff_at: `${weekStart}T12:00:00+02:00`,
  landing_at: `${weekStart}T15:00:00+02:00`,
  end_at: `${weekStart}T16:30:00+02:00`,
  joint_mission_id: null,
  positions: [
    {
      slot_id: id,
      job_role: "operator",
      position: 1,
      person: { employee_id: employeeId, first_name: name, last_name: "לוי" },
      missing: false,
    },
  ],
  vehicles: [],
  cancellation: null,
});

const PUBLISHED = { week_start: weekStart, published_at: `${weekStart}T08:00:00+02:00`, version: 1 };
const MINE = shift(30, "חצור", WORKER.employee_id, "דנה");
const OTHERS = shift(31, "מגן", 99, "נועה");

function page(shifts: unknown[], published = true) {
  fakeServer({
    "GET /auth/me": { body: WORKER },
    [`GET /weeks/${weekStart}/publication`]: published ? { body: PUBLISHED } : { status: 404 },
    [`GET /weeks/${weekStart}/public-shifts`]: { body: shifts },
  });
  openApp("/weeks/next/mine");
}

afterEach(() => localStorage.clear());

describe("my shifts", () => {
  it("shows only the user's own shifts, with their total hours", async () => {
    page([MINE, OTHERS]);

    expect(await screen.findByText("משמרת אחת · סה״כ 5:30 שעות")).toBeInTheDocument();
    expect(screen.getByText("חצור")).toBeInTheDocument();
    expect(screen.queryByText("מגן")).not.toBeInTheDocument();
    expect(screen.getByText("דנה לוי", { selector: "[data-own] *" })).toBeInTheDocument();
  });

  it("shows them as columns too", async () => {
    page([MINE, OTHERS]);
    await userEvent.click(await screen.findByText("עמודות"));

    const column = await screen.findByRole("article", { name: /3B חצור/ });
    expect(within(column).getByText("דנה לוי").closest("[data-own]")).not.toBeNull();
    expect(screen.queryByRole("article", { name: /מגן/ })).not.toBeInTheDocument();
  });

  it("keeps a cancelled shift the user was on, marked in red, outside the total", async () => {
    const cancelled = {
      ...shift(32, "נבטים", 0, ""),
      positions: [{ slot_id: 32, job_role: "operator", position: 1, person: null, missing: false }],
      cancellation: {
        cancelled_at: `${weekStart}T01:00:00+02:00`,
        notice_minutes: 600,
        label: "within_12",
        workers: [
          { employee_id: WORKER.employee_id, first_name: "דנה", last_name: "לוי", job_role: "operator", position: 1 },
        ],
      },
    };
    page([MINE, cancelled]);

    expect(await screen.findByText("משמרת אחת · סה״כ 5:30 שעות")).toBeInTheDocument();
    expect(screen.getByText("ביטול 12")).toBeInTheDocument();
    expect(screen.getByText("נבטים")).toBeInTheDocument();
  });

  it("says when the user has none", async () => {
    page([OTHERS]);

    expect(await screen.findByText("אין לך משמרות בשבוע הזה")).toBeInTheDocument();
  });

  it("says when the week was not published", async () => {
    page([], false);

    expect(await screen.findByText("הסידור לשבוע זה טרם פורסם")).toBeInTheDocument();
  });

  it("is in the side menu for both weeks", async () => {
    page([]);

    const menu = await screen.findByRole("navigation", { name: "תפריט ראשי" });
    // Next week's group is open on its own screen; the current week's is opened here.
    await userEvent.click(within(menu).getByText("שבוע נוכחי"));
    const links = within(menu).getAllByRole("link", { name: "המשמרות שלי" });
    expect(links.map((link) => link.getAttribute("href"))).toEqual([
      "/weeks/current/mine",
      "/weeks/next/mine",
    ]);
  });
});
