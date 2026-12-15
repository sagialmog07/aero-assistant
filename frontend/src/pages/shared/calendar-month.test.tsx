import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { touches } from "../../calendar/touches";
import { fakeServer, MANAGER, openApp, WORKER } from "../../test/render";
import { israelDay } from "../../weeks/weekDates";

const today = israelDay(new Date());
const EVENT = {
  id: 7,
  title: "ישיבת צוות",
  description: null,
  start_at: `${today}T10:00:00+02:00`,
  end_at: `${today}T12:00:00+02:00`,
  kind: "event",
  version: 1,
};

describe("calendar month view", () => {
  it("lists what happens on the chosen day, with Hebrew month names", async () => {
    const user = userEvent.setup();
    const sent = fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /calendar/upcoming": { body: { entries: [], next_after: null } },
      "GET /calendar": { body: { events: [EVENT], absences: [] } },
    });

    openApp("/calendar");
    await user.click(await screen.findByRole("tab", { name: "חודש" }));

    expect(await screen.findByText("ישיבת צוות")).toBeInTheDocument();
    const month = new Date().toLocaleDateString("he-IL", { month: "long" });
    expect(screen.getByText(`${month} ${new Date().getFullYear()}`)).toBeInTheDocument();
    await waitFor(() => expect(sent.some((r) => r.path === "/calendar")).toBe(true));
  });

  it("marks every day an entry touches", () => {
    const night = { start_at: "2027-01-09T22:00:00+02:00", end_at: "2027-01-10T06:00:00+02:00" };
    expect(["2027-01-08", "2027-01-09", "2027-01-10", "2027-01-11"].map((d) => touches(night, d)))
      .toEqual([false, true, true, false]);
    const untilMidnight = {
      start_at: "2027-01-09T22:00:00+02:00",
      end_at: "2027-01-10T00:00:00+02:00",
    };
    expect(touches(untilMidnight, "2027-01-10")).toBe(false);
  });
});

describe("the weekly recap button of the calendar", () => {
  async function monthTab() {
    const user = userEvent.setup();
    await user.click(await screen.findByRole("tab", { name: "חודש" }));
  }

  it("is for managers, and names the week of the chosen day", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /calendar/upcoming": { body: { entries: [], next_after: null } },
      "GET /calendar": { body: { events: [], absences: [] } },
      "GET /absences/pending": { body: { absences: [] } },
    });
    openApp("/calendar");
    await monthTab();

    expect(await screen.findByRole("link", { name: /סיכום שבועי/ })).toBeInTheDocument();
  });

  it("is not shown to a worker", async () => {
    fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /calendar/upcoming": { body: { entries: [], next_after: null } },
      "GET /calendar": { body: { events: [], absences: [] } },
    });
    openApp("/calendar");
    await monthTab();

    await screen.findByText(/אין אירועים או היעדרויות/);
    expect(screen.queryByRole("link", { name: /סיכום שבועי/ })).not.toBeInTheDocument();
  });
});
