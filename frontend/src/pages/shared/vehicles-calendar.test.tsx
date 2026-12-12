import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp, WORKER } from "../../test/render";

const VEHICLE = {
  id: 1,
  name: "טויוטה",
  plate_number: "12-345-67",
  license_required: "regular",
  km: 50000,
  updated_by: null,
  retired: false,
  version: 1,
};

const KM_READING = {
  id: 10,
  vehicle_id: 1,
  vehicle_name: "טויוטה",
  km: 51000,
  submitted_by: "דנה",
  submitted_at: "2026-06-01T10:00:00Z",
  lower: false,
  status: "pending",
  version: 1,
};

const ABSENCE = {
  id: 5,
  employee_id: 2,
  employee_name: "דנה לוי",
  start_at: "2026-06-10T08:00:00Z",
  end_at: "2026-06-11T08:00:00Z",
  reason: "חופשה",
  details: null,
  status: "pending",
  kind: "absence",
  version: 1,
};

const EVENT = {
  id: 7,
  title: "ישיבת צוות",
  description: null,
  start_at: "2026-06-15T10:00:00Z",
  end_at: "2026-06-15T12:00:00Z",
  kind: "event",
  version: 1,
};

describe("VehiclesPage", () => {
  it("shows vehicle list to employees", async () => {
    fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /vehicles": { body: { vehicles: [VEHICLE] } },
    });

    openApp("/vehicles");

    await waitFor(() => {
      expect(screen.getByText("טויוטה")).toBeInTheDocument();
    });
    expect(screen.getByText("12-345-67")).toBeInTheDocument();
  });

  it("shows add button only to manager", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /vehicles": { body: { vehicles: [VEHICLE] } },
      "GET /km-updates/pending": { body: { readings: [] } },
    });

    openApp("/vehicles");

    await waitFor(() => {
      expect(screen.getByText("טויוטה")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /רכב חדש/i })).toBeInTheDocument();
  });

  it("km update button opens modal", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /vehicles": { body: { vehicles: [VEHICLE] } },
    });

    openApp("/vehicles");

    await waitFor(() => expect(screen.getByText("טויוטה")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /עדכן ק"מ/i }));

    await waitFor(() => {
      expect(screen.getByText(/קריאה נוכחית/i)).toBeInTheDocument();
    });
  });

  it("manager sees pending km readings", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /vehicles": { body: { vehicles: [VEHICLE] } },
      "GET /km-updates/pending": { body: { readings: [KM_READING] } },
    });

    openApp("/vehicles");

    await waitFor(() => {
      expect(screen.getByText("51,000 ק\"מ")).toBeInTheDocument();
    });
    expect(screen.getByText("דנה")).toBeInTheDocument();
  });
});

describe("CalendarPage", () => {
  it("shows upcoming entries for employees", async () => {
    fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /calendar/upcoming": { body: { entries: [EVENT] } },
    });

    openApp("/calendar");

    await waitFor(() => {
      expect(screen.getByText("ישיבת צוות")).toBeInTheDocument();
    });
  });

  it("shows absence request button", async () => {
    fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /calendar/upcoming": { body: { entries: [] } },
    });

    openApp("/calendar");

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /בקשת היעדרות/i })).toBeInTheDocument();
    });
  });

  it("absence form opens on button click", async () => {
    const user = userEvent.setup();
    fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /calendar/upcoming": { body: { entries: [] } },
    });

    openApp("/calendar");

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /בקשת היעדרות/i })).toBeInTheDocument(),
    );
    await user.click(screen.getByRole("button", { name: /בקשת היעדרות/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /בקשת היעדרות/i })).toBeInTheDocument();
    });
  });

  it("manager sees pending absences tab with count badge", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /calendar/upcoming": { body: { entries: [] } },
      "GET /absences/pending": { body: { absences: [ABSENCE] } },
    });

    openApp("/calendar");

    await waitFor(() => {
      expect(screen.getByText("היעדרויות ממתינות")).toBeInTheDocument();
    });
  });

  it("manager sees pending absence and can approve", async () => {
    const user = userEvent.setup();
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /calendar/upcoming": { body: { entries: [] } },
      "GET /absences/pending": { body: { absences: [ABSENCE] } },
      "POST /absences/5/approve": { status: 200, body: { ...ABSENCE, status: "approved" } },
    });

    openApp("/calendar");

    await waitFor(() => expect(screen.getByText("היעדרויות ממתינות")).toBeInTheDocument());
    await user.click(screen.getByText("היעדרויות ממתינות"));

    await waitFor(() => expect(screen.getByText("דנה לוי")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /אשר/i }));

    await waitFor(() => {
      expect(sent.some((r) => r.method === "POST" && r.path.includes("/absences/5/approve"))).toBe(
        true,
      );
    });
  });
});
