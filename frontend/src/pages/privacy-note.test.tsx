import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, openApp, WORKER } from "../test/render";
import { NO_SENSITIVE_DETAILS } from "../weeks/privacyNote";

describe("free-text fields", () => {
  it("asks not to write sensitive information in an absence request", async () => {
    fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /calendar/upcoming": { body: { entries: [] } },
    });
    openApp("/calendar");

    await userEvent.click(await screen.findByRole("button", { name: /בקשת היעדרות/ }));

    expect(await screen.findByText(NO_SENSITIVE_DETAILS)).toBeInTheDocument();
  });
});
