import { screen, waitFor } from "@testing-library/react";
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
};
const TOOL = {
  id: 1,
  version: 1,
  name: "2C",
  color: "#7c2d12",
  retired: false,
};

describe("aircraft", () => {
  it("lists the aircraft, and a card opens its page", async () => {
    fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /aircraft": { body: [A] },
      "GET /aircraft/1": { body: A },
    });
    openApp("/aircraft");

    await userEvent.click(
      await screen.findByRole("link", { name: "מטוס 4X-AAA" }),
    );

    expect(
      await screen.findByRole("heading", { name: "4X-AAA" }),
    ).toBeInTheDocument();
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
