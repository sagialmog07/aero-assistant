import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp, WORKER } from "../../test/render";
import { currentWeekStart } from "../../weeks/weekDates";

const week = currentWeekStart();
const NOTES = `GET /weeks/${week}/notes`;
const COMMON = {
  "GET /today": { body: { day: week, published: true, shifts: [], office: [] } },
  "GET /me/assignments": { body: { shifts: [], next_before: null } },
};

function notes(text: string, version: number) {
  return { week_start: week, text, version, updated_at: null };
}

describe("the week's notes on the home screen", () => {
  it("a worker reads them as text, line breaks kept, with no box to write in", async () => {
    fakeServer({
      ...COMMON,
      "GET /auth/me": { body: WORKER },
      [NOTES]: { body: notes("שבוע עמוס\nלבדוק רכבים", 3) },
    });
    openApp("/");

    const box = await screen.findByRole("region", { name: "דגשים לשבוע" });
    expect(await within(box).findByText(/שבוע עמוס/)).toHaveTextContent("שבוע עמוס לבדוק רכבים");
    expect(within(box).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(box).queryByRole("button", { name: "שמירה" })).not.toBeInTheDocument();
  });

  it("a worker sees that there are none", async () => {
    fakeServer({ ...COMMON, "GET /auth/me": { body: WORKER }, [NOTES]: { body: notes("", 0) } });
    openApp("/");

    expect(await screen.findByText("אין דגשים לשבוע זה")).toBeInTheDocument();
  });

  it("a manager writes them and saves with the version shown", async () => {
    const sent = fakeServer({
      ...COMMON,
      "GET /auth/me": { body: MANAGER },
      [NOTES]: { body: notes("ישן", 2) },
      [`PUT /weeks/${week}/notes`]: { body: notes("חדש", 3) },
    });
    openApp("/");

    const field = await screen.findByRole("textbox", { name: "דגשים לשבוע" });
    expect(field).toHaveValue("ישן");
    await userEvent.clear(field);
    await userEvent.type(field, "חדש");
    await userEvent.click(screen.getByRole("button", { name: "שמירה" }));

    await waitFor(() => expect(sent.some((request) => request.method === "PUT")).toBe(true));
    expect(sent.find((request) => request.method === "PUT")!.body).toEqual({
      text: "חדש",
      version: 2,
    });
    await waitFor(() => expect(screen.getByRole("button", { name: "שמירה" })).toBeDisabled());
  });

  it("a manager is told when someone else saved first", async () => {
    fakeServer({
      ...COMMON,
      "GET /auth/me": { body: MANAGER },
      [NOTES]: { body: notes("", 0) },
      [`PUT /weeks/${week}/notes`]: { status: 409, body: { code: "stale_data" } },
    });
    openApp("/");

    await userEvent.type(await screen.findByRole("textbox", { name: "דגשים לשבוע" }), "משהו");
    await userEvent.click(screen.getByRole("button", { name: "שמירה" }));

    expect(await screen.findByText(/מישהו שינה את הנתונים בינתיים/)).toBeInTheDocument();
  });
});
