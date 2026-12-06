import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, MANAGER, openApp } from "../test/render";

const TWO_C = { id: 1, version: 1, name: "2C", color: "#7c2d12", built_in: true, retired: false };
const HERON = { id: 3, version: 2, name: "Heron", color: "#1c7ed6", built_in: false, retired: false };

describe("the tools screen", () => {
  it("lists the tools, and only an added one can be retired", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /tools": { body: [TWO_C, HERON] },
      "POST /tools/3/retire": { body: { ...HERON, retired: true } },
    });
    openApp("/tools");

    expect(await screen.findByText("Heron")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "הוצא את 2C משימוש" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "הוצא את Heron משימוש" }));

    await waitFor(() => expect(sent.some((request) => request.method === "POST")).toBe(true));
  });

  it("adds a tool with the chosen color", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /tools": { body: [] },
      "POST /tools": { status: 201, body: HERON },
    });
    openApp("/tools");

    await userEvent.click(await screen.findByRole("button", { name: "כלי חדש" }));
    await userEvent.type(await screen.findByLabelText(/שם הכלי/), "Heron");
    const color = screen.getByRole("textbox", { name: /צבע/ });
    await userEvent.clear(color);
    await userEvent.type(color, "#2f9e44");
    await userEvent.click(screen.getByRole("button", { name: "שמור" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "POST")?.body).toEqual({
        name: "Heron",
        color: "#2f9e44",
      }),
    );
  });

  it("marks who may fly a tool, only in roles they hold", async () => {
    const dana = {
      account_id: 7,
      first_name: "דנה",
      last_name: "לוי",
      version: 3,
      is_operator: true,
      is_technician: false,
      operator: false,
      technician: false,
    };
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /tools": { body: [HERON] },
      "GET /tools/3/certifications": { body: [dana] },
      "PUT /tools/3/certifications/7": { body: { ...dana, operator: true, version: 4 } },
    });
    openApp("/tools");

    await userEvent.click(await screen.findByRole("button", { name: "מוסמכים על Heron" }));
    expect(await screen.findByRole("checkbox", { name: "טכנאי: דנה לוי" })).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: "מפעיל: דנה לוי" }));

    await waitFor(() =>
      expect(sent.find((request) => request.method === "PUT")?.body).toEqual({
        version: 3,
        operator: true,
        technician: false,
      }),
    );
  });
});
