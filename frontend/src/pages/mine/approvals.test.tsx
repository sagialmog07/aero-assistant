import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { messages } from "../../api/messages";
import { fakeServer, MANAGER, openApp } from "../../test/render";

const ACTION = {
  id: 4,
  agent: "Helper",
  address: "agent.example",
  title: "פרסום סידור העבודה לשבוע 10.01.2027 – 16.01.2027",
  lines: ["משמרות: 3. עמדות חסרות: 1. עובדים משובצים: 5."],
  fingerprint: "a".repeat(64),
  requested_at: "2027-01-01T10:00:00+02:00",
  expires_at: "2027-01-02T10:00:00+02:00",
};

function open(replies: Parameters<typeof fakeServer>[0]) {
  const sent = fakeServer({ "GET /auth/me": { body: MANAGER }, ...replies });
  openApp("/approvals");
  const posts = () => sent.filter((request) => request.method === "POST");
  return posts;
}

describe("approving what an agent asked", () => {
  it("shows what will happen and who asks, and sends nothing by itself", async () => {
    const posts = open({ "GET /agent-actions": { body: [ACTION] } });

    expect(await screen.findByText(ACTION.title)).toBeInTheDocument();
    expect(screen.getByText(ACTION.lines[0]!)).toBeInTheDocument();
    expect(screen.getByText("Helper")).toBeInTheDocument();
    expect(screen.getByText("agent.example")).toBeInTheDocument();
    expect(posts()).toEqual([]);
  });

  it("approves what was on the screen", async () => {
    const posts = open({
      "GET /agent-actions": [{ body: [ACTION] }, { body: [] }],
      "POST /agent-actions/4/approve": { status: 204 },
    });

    await userEvent.click(await screen.findByRole("button", { name: "אישור" }));

    expect(await screen.findByText("אין פעולות שמחכות לאישור.")).toBeInTheDocument();
    expect(posts().map((request) => [request.path, request.body])).toEqual([
      ["/agent-actions/4/approve", { fingerprint: ACTION.fingerprint }],
    ]);
  });

  it("rejects", async () => {
    const posts = open({
      "GET /agent-actions": { body: [ACTION] },
      "POST /agent-actions/4/reject": { status: 204 },
    });

    await userEvent.click(await screen.findByRole("button", { name: "דחייה" }));

    await waitFor(() =>
      expect(posts().map((request) => request.path)).toEqual(["/agent-actions/4/reject"]),
    );
  });

  it("explains that the data changed and shows it again", async () => {
    const changed = { ...ACTION, lines: ["משמרות: 4."] };
    open({
      "GET /agent-actions": [{ body: [ACTION] }, { body: [changed] }],
      "POST /agent-actions/4/approve": { status: 409, body: { code: "agent_action_changed" } },
    });

    await userEvent.click(await screen.findByRole("button", { name: "אישור" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(messages.agent_action_changed!);
    expect(await screen.findByText("משמרות: 4.")).toBeInTheDocument();
  });

  it("offers only rejection when the action is no longer allowed", async () => {
    open({
      "GET /agent-actions": {
        body: [{ ...ACTION, title: null, lines: [], fingerprint: null }],
      },
    });

    expect(await screen.findByRole("button", { name: "דחייה" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "אישור" })).not.toBeInTheDocument();
  });
});

describe("with agents switched off", () => {
  it("leaves the screen and never asks for the agents' requests", async () => {
    const sent = fakeServer({ "GET /auth/me": { body: { ...MANAGER, agents_enabled: false } } });

    openApp("/approvals");

    await waitFor(() => expect(screen.queryByText("אישורים לסוכן")).not.toBeInTheDocument());
    expect(sent.some((request) => request.path.includes("/agent-actions"))).toBe(false);
  });

  it("does not show the connected agents on the profile", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: { ...MANAGER, agents_enabled: false } },
      "GET /me/profile": { status: 500 },
    });

    openApp("/profile");

    await screen.findByRole("heading", { name: "הפרופיל שלי" });
    expect(screen.queryByText("סוכנים מחוברים")).not.toBeInTheDocument();
    expect(sent.some((request) => request.path === "/agents")).toBe(false);
  });
});
