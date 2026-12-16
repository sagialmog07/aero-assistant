import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../../test/render";

const A = {
  id: 1,
  version: 1,
  tool_id: 1,
  tool_name: "2C",
  tool_color: "#7c2d12",
  tail_number: "4X-AAA",
  retired: false,
  serviceable: true,
};
const TOOL = {
  id: 1,
  version: 1,
  name: "2C",
  color: "#7c2d12",
  retired: false,
};

describe("aircraft", () => {
  it("groups the aircraft by type, and a shape opens the aircraft's logbook", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft": {
        body: [
          A,
          { ...A, id: 2, tail_number: "4X-BBB" },
          { ...A, id: 3, tool_id: 2, tool_name: "3B", tail_number: "4X-CCC" },
        ],
      },
      "GET /aircraft/1": { body: A },
      "GET /aircraft/1/logbook": {
        body: { aircraft: A, page: 1, pages: 1, flights: [], page_minutes: 0, accumulated_minutes: 0 },
      },
    });
    openApp("/aircraft");

    const twoC = await screen.findByRole("region", { name: "מטוסי 2C" });
    expect(within(twoC).getAllByRole("link")).toHaveLength(2);
    expect(
      within(screen.getByRole("region", { name: "מטוסי 3B" })).getByRole("link"),
    ).toHaveAccessibleName("מטוס 4X-CCC");
    await userEvent.click(screen.getByRole("link", { name: "מטוס 4X-AAA" }));

    expect(await screen.findByRole("heading", { name: /ספר מטוס 2C/ })).toBeInTheDocument();
  });

  it("outlines a drawing dark gray when serviceable and red when not, with its state under it", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft": { body: [A, { ...A, id: 2, tail_number: "4X-BBB", serviceable: false }] },
    });
    openApp("/aircraft");

    const fine = await screen.findByRole("link", { name: "מטוס 4X-AAA" });
    const faulty = screen.getByRole("link", { name: "מטוס 4X-BBB" });
    expect(within(fine).getByText("תקין")).toBeInTheDocument();
    expect(within(faulty).getByText("לא שמיש")).toBeInTheDocument();
    expect(fine.querySelector("svg")?.style.color).toContain("--mantine-color-text");
    expect(faulty.querySelector("svg")?.style.color).toContain("red");
  });

  it("a manager marks an aircraft not serviceable", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft": { body: [A] },
      "POST /aircraft/1/serviceable": { body: { ...A, serviceable: false, version: 2 } },
    });
    openApp("/settings/aircraft");

    await userEvent.click(await screen.findByRole("button", { name: "סמן את 4X-AAA כלא שמיש" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "POST")?.body).toEqual({
        serviceable: false,
        version: 1,
      }),
    );
  });

  it("a manager adds an aircraft of a type", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft": { body: [] },
      "GET /tools": { body: [TOOL] },
      "POST /aircraft": { status: 201, body: A },
    });
    openApp("/settings/aircraft");

    await userEvent.click(
      await screen.findByRole("button", { name: "מטוס חדש" }),
    );
    await userEvent.click(await screen.findByRole("combobox", { name: /סוג/ }));
    await userEvent.click(
      await screen.findByRole("option", { name: "2C", hidden: true }),
    );
    await userEvent.type(screen.getByLabelText(/מספר זנב/), "4X-AAA");
    await userEvent.click(screen.getByRole("button", { name: "שמור" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "POST")?.body).toEqual({
        tool_id: 1,
        tail_number: "4X-AAA",
      }),
    );
  });

  it("a manager retires an aircraft", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft": { body: [A] },
      "POST /aircraft/1/retire": { body: { ...A, retired: true } },
    });
    openApp("/settings/aircraft");

    await userEvent.click(
      await screen.findByRole("button", { name: "הוצא את 4X-AAA משימוש" }),
    );

    await waitFor(() =>
      expect(sent.some((request) => request.method === "POST")).toBe(true),
    );
  });
});

describe("the unusual event entry", () => {
  it("says the feature is still to come", async () => {
    fakeServer({ "GET /auth/me": { body: MANAGER } });
    openApp("/incident");

    expect(await screen.findByRole("heading", { name: "אירוע חריג" })).toBeInTheDocument();
    expect(screen.getByText("פיצ׳ר להמשך.")).toBeInTheDocument();
  });
});
