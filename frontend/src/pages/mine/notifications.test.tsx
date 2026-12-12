import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, openApp, WORKER } from "../../test/render";

const MESSAGE = {
  id: 12,
  kind: "deadline_set",
  params: { week_start: "2027-01-10", deadline: "2027-01-07T18:00:00+02:00" },
  created_at: "2027-01-04T12:00:00+02:00",
  read: false,
};

describe("notifications", () => {
  it("shows the unread count in the header and marks messages read when opened", async () => {
    const user = userEvent.setup();
    const page = { notifications: [MESSAGE], unread: 1, next_older_than_id: null };
    const sent = fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /me/notifications": [{ body: page }, { body: page }, { body: { ...page, unread: 0 } }],
      "POST /me/notifications/read": { status: 204 },
    });

    openApp("/profile");
    await user.click(await screen.findByRole("link", { name: "הודעות, 1 חדשות" }));

    expect(await screen.findByText(/מועד אחרון לשליחת אילוצים/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "למעבר" })).toHaveAttribute(
      "href",
      "/me/weeks/2027-01-10",
    );
    await waitFor(() =>
      expect(sent.find((r) => r.path === "/me/notifications/read")?.body).toEqual({
        up_to_id: 12,
      }),
    );
    expect(await screen.findByRole("link", { name: "הודעות" })).toBeInTheDocument();
  });
});
