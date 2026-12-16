import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";
import { currentWeekStart } from "./weekDates";

const weekStart = currentWeekStart();
const SUGGESTIONS = "GET /staffing-suggestions/shifts/20/positions/10";

const SHIFT = {
  id: 20,
  version: 1,
  shift_type_id: null,
  tool_id: 2,
  tool_name: "3B",
  tool_color: "#ffb020",
  sequence_type: "air",
  location: "אתר",
  report_at: `${weekStart}T08:00:00+02:00`,
  takeoff_at: `${weekStart}T09:00:00+02:00`,
  landing_at: `${weekStart}T15:00:00+02:00`,
  end_at: `${weekStart}T16:00:00+02:00`,
  joint_mission_id: null,
  positions: [{ slot_id: 10, job_role: "operator", position: 1, person: null, missing: true }],
  vehicles: [],
  cancellation: null,
};

const PERSON = {
  employee_id: 7,
  first_name: "נועה",
  last_name: "בר",
  shifts_assigned: 1,
  shifts_wanted: 3,
  below_wanted: true,
  preferred_day: true,
  short_break: false,
};

function server(extra: Parameters<typeof fakeServer>[0]) {
  return fakeServer({
    "GET /auth/me": { body: MANAGER },
    [`GET /weeks/${weekStart}/shifts`]: { body: [SHIFT] },
    "GET /users": { body: { users: [], next_after_id: null } },
    ...extra,
  });
}

async function openMissing() {
  openApp("/weeks/current/plan");
  await userEvent.click(await screen.findByRole("button", { name: /חסר/ }));
  return screen.findByRole("dialog");
}

describe("staffing suggestions", () => {
  it("lists who to talk to, and assigns on a click", async () => {
    const sent = server({
      [SUGGESTIONS]: { body: { candidates: [PERSON], others: [] } },
      "POST /shifts/20/positions/10/person": { body: SHIFT },
    });
    const dialog = await openMissing();

    const person = await within(dialog).findByRole("button", { name: /נועה בר/ });
    expect(person).toHaveTextContent("1 מתוך 3 משמרות");
    expect(person).toHaveTextContent("יום מועדף");
    await userEvent.click(person);

    await waitFor(() =>
      expect(sent.find((request) => request.method === "POST")?.body).toMatchObject({
        employee_id: 7,
        confirm_unavailable: false,
      }),
    );
  });

  it("says when nobody fits", async () => {
    server({ [SUGGESTIONS]: { body: { candidates: [], others: [] } } });

    const dialog = await openMissing();

    expect(await within(dialog).findByText("אין עובד מתאים ופנוי")).toBeInTheDocument();
  });

  it("shows nothing when the feature is off", async () => {
    const sent = server({});

    const dialog = await openMissing();

    await waitFor(() =>
      expect(sent.some((request) => request.path.startsWith("/staffing-suggestions"))).toBe(true),
    );
    expect(within(dialog).queryByText("יכולים לשבץ")).toBeNull();
    expect(within(dialog).queryByRole("alert")).toBeNull();
    // Without the add-on, everyone is listed to choose from, as before.
    expect(await within(dialog).findByText("לא נמצאו עובדים")).toBeInTheDocument();
  });

  it("lists who is not free below, each with why, and still assigns on a click", async () => {
    const sent = server({
      [SUGGESTIONS]: {
        body: {
          candidates: [PERSON],
          others: [
            {
              employee_id: 8,
              first_name: "רון",
              last_name: "גל",
              shifts_assigned: 3,
              contract_shifts: 3,
              reasons: [
                { kind: "constraint", text: "לימודים" },
                { kind: "over_contract", text: "" },
              ],
            },
            {
              employee_id: 9,
              first_name: "טל",
              last_name: "אור",
              shifts_assigned: 1,
              contract_shifts: 4,
              reasons: [{ kind: "short_rest", text: "" }],
            },
            {
              employee_id: 10,
              first_name: "מאיה",
              last_name: "שחר",
              shifts_assigned: 1,
              contract_shifts: 4,
              reasons: [{ kind: "overlap", text: "" }],
            },
          ],
        },
      },
      "POST /shifts/20/positions/10/person": { body: SHIFT },
    });
    const dialog = await openMissing();

    const below = await within(dialog).findByRole("region", { name: "לא פנויים" });
    const ron = within(below).getByRole("button", { name: /רון גל/ });
    expect(ron).toHaveTextContent("לימודים · מעל כמות המשמרות בחוזה");
    expect(within(below).getByRole("button", { name: /טל אור/ })).toHaveTextContent(
      "לא מספיק זמן מנוחה",
    );
    expect(within(below).getByRole("button", { name: /מאיה שחר/ })).toHaveTextContent(
      "בהתנגשות עם משמרת אחרת",
    );
    // The free come first, and the everyone list is not shown.
    const free = within(dialog).getByRole("region", { name: "יכולים לשבץ" });
    expect(within(free).getByRole("button", { name: /נועה בר/ })).toBeInTheDocument();
    expect(within(dialog).queryByText("לא נמצאו עובדים")).toBeNull();

    await userEvent.click(ron);
    await waitFor(() =>
      expect(sent.find((request) => request.method === "POST")?.body).toMatchObject({
        employee_id: 8,
      }),
    );
  });

  it("filters both lists by the search", async () => {
    server({
      [SUGGESTIONS]: {
        body: {
          candidates: [PERSON],
          others: [
            {
              employee_id: 8,
              first_name: "רון",
              last_name: "גל",
              shifts_assigned: 3,
              contract_shifts: 3,
              reasons: [{ kind: "over_contract", text: "" }],
            },
          ],
        },
      },
    });
    const dialog = await openMissing();
    await within(dialog).findByRole("button", { name: /רון גל/ });

    await userEvent.type(within(dialog).getByPlaceholderText("חיפוש לפי שם..."), "רון");

    expect(within(dialog).queryByRole("button", { name: /נועה בר/ })).toBeNull();
    expect(within(dialog).getByRole("button", { name: /רון גל/ })).toBeInTheDocument();
  });
});
