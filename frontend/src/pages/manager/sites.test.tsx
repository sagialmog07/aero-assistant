import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../../test/render";

const MAGEN = {
  id: 3,
  version: 1,
  name: "מגן",
  to_takeoff_minutes: 180,
  flight_minutes: 540,
  to_end_minutes: 180,
  retired: false,
};

describe("the sites screen", () => {
  it("shows each site's durations", async () => {
    fakeServer({ "GET /auth/me": { body: MANAGER }, "GET /sites": { body: [MAGEN] } });
    openApp("/sites");

    expect(await screen.findByText("מגן")).toBeInTheDocument();
    expect(screen.getByText("מהמראה עד נחיתה: 9:00")).toBeInTheDocument();
  });

  it("adds a site, sending the durations in minutes", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /sites": { body: [] },
      "POST /sites": { status: 201, body: MAGEN },
    });
    openApp("/sites");

    await userEvent.click(await screen.findByRole("button", { name: "אתר חדש" }));
    await userEvent.type(await screen.findByLabelText(/שם האתר/), "מגן");
    await userEvent.type(screen.getByLabelText(/מהגעה למשרד/), "3");
    await userEvent.type(screen.getByLabelText(/מהמראה עד נחיתה/), "9:00");
    await userEvent.type(screen.getByLabelText(/מנחיתה עד סיום/), "2:30");
    await userEvent.click(screen.getByRole("button", { name: "שמור" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "POST")?.body).toEqual({
        name: "מגן",
        to_takeoff_minutes: 180,
        flight_minutes: 540,
        to_end_minutes: 150,
      }),
    );
  });

  it("refuses a length that is not hours and minutes", async () => {
    const sent = fakeServer({ "GET /auth/me": { body: MANAGER }, "GET /sites": { body: [] } });
    openApp("/sites");

    await userEvent.click(await screen.findByRole("button", { name: "אתר חדש" }));
    await userEvent.type(await screen.findByLabelText(/שם האתר/), "מגן");
    for (const label of [/מהגעה למשרד/, /מהמראה עד נחיתה/, /מנחיתה עד סיום/]) {
      await userEvent.type(screen.getByLabelText(label), "3:99");
    }
    await userEvent.click(screen.getByRole("button", { name: "שמור" }));

    expect(await screen.findAllByText(/כתבו שעות:דקות/)).toHaveLength(3);
    expect(sent.some((request) => request.method === "POST")).toBe(false);
  });
});
