import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp, WORKER } from "../../test/render";
import { addWeeks, currentWeekStart } from "../../weeks/weekDates";

const LAST_WEEK = addWeeks(currentWeekStart(), -1);
const PUBLISHED = {
  week_start: LAST_WEEK,
  published_at: `${LAST_WEEK}T10:00:00+02:00`,
  published_by_id: 1,
};
const MY_SHIFT = {
  shift_id: 3,
  tool_id: 1,
  tool_name: "2C",
  tool_color: "#7c2d12",
  sequence_type: "air",
  location: "חצור",
  report_at: "2026-06-01T08:00:00+03:00",
  takeoff_at: "2026-06-01T09:00:00+03:00",
  landing_at: "2026-06-01T15:00:00+03:00",
  end_at: "2026-06-01T16:00:00+03:00",
  job_role: "operator",
  position: 1,
};
const NO_WARNINGS = {
  week_start: LAST_WEEK,
  missing_drivers: [],
  single_drivers: [],
  no_leads: [],
  short_breaks: [],
  vehicles_twice: [],
  not_sent: [],
};

describe("HistoryPage", () => {
  it("shows a worker their own shifts, with a link to past rosters", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /me/assignments": { body: { shifts: [MY_SHIFT], next_before: null } },
      "GET /published-weeks": { body: { weeks: [PUBLISHED], next_before: null } },
    });

    openApp("/history");

    await waitFor(() => expect(screen.getByText(/חצור · מנהל משמרת/)).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: "סידורים שפורסמו" }));
    expect(await screen.findByRole("link", { name: "לסידור" })).toHaveAttribute(
      "href",
      `/weeks/${LAST_WEEK}/roster`,
    );
    expect(screen.queryByText("קפיצה לשבוע")).not.toBeInTheDocument();
  });

  it("sends a manager to the plan of a past week", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /published-weeks": { body: { weeks: [PUBLISHED], next_before: null } },
    });

    openApp("/history");

    expect(await screen.findByRole("link", { name: "לסידור" })).toHaveAttribute(
      "href",
      `/weeks/${LAST_WEEK}/plan`,
    );
  });
});

describe("looking back at a week", () => {
  it("shows a past plan read-only, with the versions that were published", async () => {
    const user = userEvent.setup();
    const shift = {
      id: 20,
      version: 1,
      shift_type_id: null,
      tool_id: 2,
      tool_name: "3B",
      tool_color: "#ffb020",
      sequence_type: "air",
      location: "חצור",
      report_at: `${LAST_WEEK}T08:00:00+02:00`,
      takeoff_at: `${LAST_WEEK}T09:00:00+02:00`,
      landing_at: `${LAST_WEEK}T15:00:00+02:00`,
      end_at: `${LAST_WEEK}T16:00:00+02:00`,
      joint_mission_id: null,
      positions: [{ slot_id: 10, job_role: "operator", position: 1, person: null, missing: true }],
      vehicles: [],
      cancellation: null,
    };
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      [`GET /weeks/${LAST_WEEK}/shifts`]: { body: [shift] },
      [`GET /weeks/${LAST_WEEK}/warnings`]: { body: NO_WARNINGS },
      [`GET /weeks/${LAST_WEEK}/publication`]: { body: PUBLISHED },
      [`GET /weeks/${LAST_WEEK}/publications`]: {
        body: {
          versions: [
            {
              number: 1,
              published_at: PUBLISHED.published_at,
              published_by_name: "רונית כהן",
              schedule_run_id: null,
              seed: null,
            },
          ],
          next_before: null,
        },
      },
    });

    openApp(`/weeks/${LAST_WEEK}/plan`);

    expect(await screen.findByText("שבוע שהסתיים: לצפייה בלבד")).toBeInTheDocument();
    expect(await screen.findByText("חסר")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /לחצו לשיבוץ/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /פרסם|שלח פרסום/ })).not.toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "גרסאות שפורסמו" }));
    expect(await screen.findByText("גרסה 1")).toBeInTheDocument();
  });
});
