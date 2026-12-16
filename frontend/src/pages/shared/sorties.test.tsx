import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { fakeServer, MANAGER, openApp } from "../../test/render";

const PEOPLE = [
  { id: 2, name: "מוביל משמרת", is_operator: true, is_technician: false, is_shift_manager: true },
  { id: 3, name: "מטיסה", is_operator: true, is_technician: false, is_shift_manager: false },
];
const AIRCRAFT = {
  id: 1,
  version: 1,
  tool_id: 1,
  tool_name: "2C",
  tool_color: "#7c2d12",
  tail_number: "4X-AAA",
  retired: false,
};
const SORTIE = {
  id: 9,
  version: 1,
  shift_id: 41,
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
  payload_serial: "P-1",
  takeoff_at: "2027-01-05T08:00:00Z",
  landing_at: "2027-01-05T10:00:00Z",
  minutes: 120,
  gcs_serial: "G-7",
  antenna_type: "MR",
  antenna_serial: "A-3",
};

function server(extra: Record<string, { status?: number; body?: unknown }> = {}) {
  return fakeServer({
    "GET /auth/me": { body: MANAGER },
    "GET /sorties/people": { body: PEOPLE },
    "GET /aircraft": { body: [AIRCRAFT] },
    "GET /sorties/defaults": {
      body: { shift_id: 41, manager_id: 2, operator_id: 3, technician_id: null },
    },
    "GET /sorties": { body: { items: [SORTIE], total: 1, total_minutes: 120 } },
    ...extra,
  });
}

describe("sortie records", () => {
  it("starts with the shift, its manager and the person in their own role", async () => {
    server();
    openApp("/sorties");

    expect(await screen.findByRole("heading", { name: "תיעודי גיחה" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText(/משמרת \(מס״ד\)/)).toHaveValue("41"));
    expect(screen.getByRole("combobox", { name: "מנהל משמרת" })).toHaveValue("מוביל משמרת");
    expect(screen.getByRole("combobox", { name: "מטיס" })).toHaveValue("מטיסה");
    expect(screen.getByRole("combobox", { name: "טכנאי" })).toHaveValue("");
  });

  it("lists the latest flights with their hours", async () => {
    server();
    openApp("/sorties");

    expect(await screen.findByText("4X-AAA")).toBeInTheDocument();
    expect(screen.getByText(/\(2:00\)/)).toBeInTheDocument();
  });

  it("corrects a record: the form is filled from it and saved with its version", async () => {
    const sent = server({ "PUT /sorties/9": { body: { ...SORTIE, antenna_type: "LR", version: 2 } } });
    openApp("/sorties");

    await userEvent.click(await screen.findByRole("button", { name: "ערוך גיחה 9" }));
    expect(screen.getByRole("textbox", { name: /מס״ד ישל״ט/ })).toHaveValue("G-7");
    await userEvent.click(screen.getByText("LR"));
    await userEvent.click(screen.getByRole("button", { name: "שמור שינויים" }));

    await waitFor(() => expect(sent.some((r) => r.method === "PUT")).toBe(true));
    const put = sent.find((r) => r.method === "PUT")!;
    expect(put.body).toMatchObject({
      shift_id: 41,
      aircraft_id: 1,
      antenna_type: "LR",
      gcs_serial: "G-7",
      version: 1,
    });
  });

  it("deletes a record after asking", async () => {
    vi.stubGlobal("confirm", () => true);
    const sent = server({ "DELETE /sorties/9": { status: 204 } });
    openApp("/sorties");

    await userEvent.click(await screen.findByRole("button", { name: "מחק גיחה 9" }));

    await waitFor(() => expect(sent.some((r) => r.method === "DELETE")).toBe(true));
  });

  it("shows why a flight was refused", async () => {
    server({
      "PUT /sorties/9": { status: 409, body: { code: "sortie_aircraft_busy" } },
    });
    openApp("/sorties");

    await userEvent.click(await screen.findByRole("button", { name: "ערוך גיחה 9" }));
    await userEvent.click(screen.getByRole("button", { name: "שמור שינויים" }));

    expect(await screen.findByText(/כבר רשום בגיחה אחרת/)).toBeInTheDocument();
  });

  it("opens a past flight's card to show all its details, and closes it again", async () => {
    server();
    openApp("/sorties");

    const card = await screen.findByRole("button", { name: /משמרת 41/, expanded: false });
    expect(screen.queryByText("מס״ד ישל״ט:")).not.toBeInTheDocument();
    await userEvent.click(card);

    expect(card).toHaveAttribute("aria-expanded", "true");
    expect(await screen.findByText("מס״ד ישל״ט:")).toBeInTheDocument();
    expect(screen.getByText("G-7")).toBeInTheDocument();
    expect(screen.getByText("MR A-3")).toBeInTheDocument();
    expect(screen.getByText("EO P-1")).toBeInTheDocument();
    await userEvent.click(card);
    await waitFor(() => expect(screen.queryByText("מס״ד ישל״ט:")).not.toBeInTheDocument());
  });

  it("editing a flight does not open its card", async () => {
    server();
    openApp("/sorties");

    await userEvent.click(await screen.findByRole("button", { name: "ערוך גיחה 9" }));

    expect(screen.getByRole("button", { name: /משמרת 41/, expanded: false })).toBeInTheDocument();
  });
});
