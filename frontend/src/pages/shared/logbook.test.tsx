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
});
