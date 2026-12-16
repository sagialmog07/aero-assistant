import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../../test/render";

const AIRCRAFT = {
  id: 1,
  version: 1,
  tool_id: 1,
  tool_name: "2C",
  tool_color: "#7c2d12",
  tail_number: "4X-AAA",
  retired: false,
};

function flight(id: number, minutes: number) {
  return {
    id,
    shift_id: 40 + id,
    site: "אתר בדיקה",
    manager_name: "מוביל משמרת",
    operator_name: "מטיסה",
    technician_name: null,
    payload_type: "EO",
    payload_serial: `P-${id}`,
    takeoff_at: "2027-01-05T08:00:00Z",
    landing_at: "2027-01-05T09:00:00Z",
    minutes,
    gcs_serial: `G-${id}`,
    antenna_type: "MR",
    antenna_serial: `A-${id}`,
  };
}

function page(number: number, pages: number, flights: ReturnType<typeof flight>[], page_minutes: number, accumulated_minutes: number) {
  return { aircraft: AIRCRAFT, page: number, pages, flights, page_minutes, accumulated_minutes };
}

describe("the aircraft logbook", () => {
  it("opens on the newest page, laid out like the paper book", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft/1": { body: AIRCRAFT },
      "GET /aircraft/1/logbook": { body: page(2, 2, [flight(5, 300)], 300, 900) },
    });
    openApp("/aircraft/1");

    expect(await screen.findByRole("heading", { name: /ספר מטוס 2C/ })).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "טיסות" });
    // The second page starts at flight 5, with the other three places empty.
    expect(within(table).getByText("טיסה 5")).toBeInTheDocument();
    expect(within(table).getByText("טיסה 8")).toBeInTheDocument();
    expect(within(table).getByText("EO P-5")).toBeInTheDocument();
    expect(within(table).getByText("אתר בדיקה")).toBeInTheDocument();
    expect(screen.getByText("שעות בעמוד זה: 5:00")).toBeInTheDocument();
    expect(screen.getByText("שעות מצטברות: 15:00")).toBeInTheDocument();
    expect(screen.getByText("עמוד 2 מתוך 2")).toBeInTheDocument();
    expect(screen.getByText("מנהל משמרת: מוביל משמרת")).toBeInTheDocument();
  });

  it("turns pages with the four buttons", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft/1": { body: AIRCRAFT },
      "GET /aircraft/1/logbook": [
        { body: page(2, 2, [flight(5, 300)], 300, 900) },
        { body: page(1, 2, [flight(1, 60), flight(2, 60), flight(3, 60), flight(4, 60)], 240, 240) },
      ],
    });
    openApp("/aircraft/1");

    expect(await screen.findByText("עמוד 2 מתוך 2")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "עמוד הבא" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "עמוד אחרון" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "עמוד ראשון" }));

    expect(await screen.findByText("עמוד 1 מתוך 2")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "עמוד קודם" })).toBeDisabled();
    await waitFor(() =>
      expect(sent.filter((r) => r.path === "/aircraft/1/logbook").map((r) => r.query)).toEqual([
        "",
        "?page=1",
      ]),
    );
  });

  it("an aircraft with no flights shows an empty page", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft/1": { body: AIRCRAFT },
      "GET /aircraft/1/logbook": { body: page(1, 1, [], 0, 0) },
    });
    openApp("/aircraft/1");

    expect(await screen.findByText("עמוד 1 מתוך 1")).toBeInTheDocument();
    expect(screen.getByText("שעות מצטברות: 0:00")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "עמוד ראשון" })).toBeDisabled();
  });

  it("the components tab is the vehicles list, without a second title", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft/1": { body: AIRCRAFT },
      "GET /aircraft/1/logbook": { body: page(1, 1, [], 0, 0) },
      "GET /vehicles": {
        body: {
          vehicles: [
            {
              id: 1,
              version: 1,
              name: "טנדר בדיקה",
              plate_number: "12-345-67",
              license_required: "regular",
              km: 1200,
              updated_by: null,
            },
          ],
        },
      },
      "GET /km-updates/pending": { body: { readings: [] } },
    });
    openApp("/aircraft/1");

    await userEvent.click(await screen.findByRole("tab", { name: "כשירות רכיבים" }));
    expect(await screen.findByText("טנדר בדיקה")).toBeVisible();
    expect(screen.getByRole("button", { name: "רכב חדש" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "רכבים" })).not.toBeInTheDocument();
  });

  it("the other tabs say the feature is still to come", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft/1": { body: AIRCRAFT },
      "GET /aircraft/1/logbook": { body: page(1, 1, [], 0, 0) },
    });
    openApp("/aircraft/1");

    for (const tab of ["היסטוריה", "מפרטים"]) {
      await userEvent.click(await screen.findByRole("tab", { name: tab }));
      expect(await screen.findByText("פיצ׳ר להמשך.")).toBeVisible();
    }
  });

  describe("editing a flight", () => {
    const FULL = {
      id: 5,
      version: 3,
      shift_id: 45,
      aircraft_id: 1,
      tail_number: "4X-AAA",
      manager_id: 2,
      manager_name: "מוביל משמרת",
      operator_id: 3,
      operator_name: "מטיסה",
      technician_id: null,
      technician_name: null,
      takeoff_by_id: 3,
      takeoff_by_name: "מטיסה",
      landing_by_id: 3,
      landing_by_name: "מטיסה",
      payload_type: "EO",
      payload_serial: "P-5",
      takeoff_at: "2027-01-05T08:00:00Z",
      landing_at: "2027-01-05T09:00:00Z",
      minutes: 60,
      gcs_serial: "G-5",
      antenna_type: "MR",
      antenna_serial: "A-5",
    };
    const PEOPLE = [
      { id: 2, name: "מוביל משמרת", is_operator: true, is_technician: false, is_shift_manager: true },
      { id: 3, name: "מטיסה", is_operator: true, is_technician: false, is_shift_manager: false },
    ];
    const open = (put: { status?: number; body?: unknown }) => {
      const sent = fakeServer({
        "GET /auth/me": { body: MANAGER },
        "GET /aircraft/1": { body: AIRCRAFT },
        "GET /aircraft": { body: [{ ...AIRCRAFT, serviceable: true }] },
        "GET /sorties/people": { body: PEOPLE },
        "GET /sorties/5": { body: FULL },
        "PUT /sorties/5": put,
        "GET /aircraft/1/logbook": [
          { body: page(1, 1, [flight(5, 60)], 60, 60) },
          { body: page(1, 1, [{ ...flight(5, 60), payload_serial: "P-NEW" }], 60, 60) },
        ],
      });
      openApp("/aircraft/1");
      return sent;
    };

    it("opens the flight's form, saves with its version and reads the book again", async () => {
      const sent = open({ body: { ...FULL, payload_serial: "P-NEW", version: 4 } });

      await userEvent.click(await screen.findByRole("button", { name: "ערוך טיסה 1" }));
      const field = await screen.findByRole("textbox", { name: /מס״ד מטע״ד/ });
      expect(field).toHaveValue("P-5");
      await userEvent.clear(field);
      await userEvent.type(field, "P-NEW");
      await userEvent.click(screen.getByRole("button", { name: "שמור שינויים" }));

      await waitFor(() => expect(sent.some((r) => r.method === "PUT")).toBe(true));
      expect(sent.find((r) => r.method === "PUT")!.body).toMatchObject({
        payload_serial: "P-NEW",
        version: 3,
      });
      expect(await screen.findByText("EO P-NEW")).toBeInTheDocument();
    });

    it("says so when someone else changed the flight meanwhile", async () => {
      open({ status: 409, body: { code: "stale_data" } });

      await userEvent.click(await screen.findByRole("button", { name: "ערוך טיסה 1" }));
      await userEvent.click(await screen.findByRole("button", { name: "שמור שינויים" }));

      expect(await screen.findByText(/מישהו שינה את הנתונים בינתיים/)).toBeInTheDocument();
    });
  });
});
