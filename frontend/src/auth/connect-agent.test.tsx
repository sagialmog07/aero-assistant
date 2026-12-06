import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { messages } from "../api/messages";
import { leaveFor } from "../lib/leave";
import { fakeServer, openApp, WORKER } from "../test/render";

vi.mock("../lib/leave", () => ({ leaveFor: vi.fn() }));

const ADDRESS = "/connect-agent?request=abc";
const ASKING = { body: { name: "Helper", address: "agent.example" } };

beforeEach(() => vi.mocked(leaveFor).mockClear());

describe("connecting an agent", () => {
  it("shows who asks and where the answer goes, and connects on approval", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: WORKER },
      "POST /agents/requests/read": ASKING,
      "POST /agents/requests/approve": {
        body: { redirect_to: "https://agent.example/callback?code=1" },
      },
    });
    openApp(ADDRESS);

    expect(await screen.findByText("Helper")).toBeInTheDocument();
    expect(screen.getByText("agent.example")).toBeInTheDocument();
    expect(leaveFor).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "אישור" }));

    await waitFor(() =>
      expect(leaveFor).toHaveBeenCalledWith("https://agent.example/callback?code=1"),
    );
    expect(sent.find((request) => request.path === "/agents/requests/approve")?.body).toEqual({
      request: "abc",
    });
  });

  it("sends a refusal back to the agent", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: WORKER },
      "POST /agents/requests/read": ASKING,
      "POST /agents/requests/deny": {
        body: { redirect_to: "https://agent.example/callback?error=access_denied" },
      },
    });
    openApp(ADDRESS);

    await userEvent.click(await screen.findByRole("button", { name: "ביטול" }));

    await waitFor(() => expect(leaveFor).toHaveBeenCalled());
    expect(sent.some((request) => request.path === "/agents/requests/approve")).toBe(false);
  });

  it("explains a request that is no longer valid, with nothing to press", async () => {
    fakeServer({
      "GET /auth/me": { body: WORKER },
      "POST /agents/requests/read": { status: 404, body: { code: "agent_request_gone" } },
    });
    openApp(ADDRESS);

    expect(await screen.findByRole("alert")).toHaveTextContent(messages.agent_request_gone!);
    expect(screen.queryByRole("button", { name: "אישור" })).not.toBeInTheDocument();
  });

  it("comes back here after logging in", async () => {
    fakeServer({
      "GET /auth/me": [{ status: 401, body: { code: "not_logged_in" } }, { body: WORKER }],
      "POST /auth/login": { body: { must_change_password: false } },
      "POST /agents/requests/read": ASKING,
    });
    const { router } = openApp(ADDRESS);

    await userEvent.type(await screen.findByLabelText(/שם משתמש/), "dana");
    await userEvent.type(screen.getByLabelText(/סיסמה/), "Correct-horse");
    await userEvent.click(screen.getByRole("button", { name: "כניסה" }));

    expect(await screen.findByText("Helper")).toBeInTheDocument();
    expect(router.state.location.search).toBe("?request=abc");
  });
});

describe("connected agents on the profile", () => {
  it("lists them and disconnects one", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /auth/devices": { body: [] },
      "GET /agents": {
        body: [
          {
            id: 3,
            name: "Helper",
            address: "agent.example",
            connected_at: "2027-01-01T10:00:00+02:00",
            last_used_at: null,
          },
        ],
      },
      "POST /agents/3/disconnect": { status: 204 },
    });
    openApp("/profile");

    await userEvent.click(await screen.findByRole("button", { name: "ניתוק Helper" }));

    await waitFor(() =>
      expect(sent.some((request) => request.path === "/agents/3/disconnect")).toBe(true),
    );
  });
});
