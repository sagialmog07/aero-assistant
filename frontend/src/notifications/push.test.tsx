import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeServer, openApp, WORKER } from "../test/render";
import { keyBytes } from "./push";

const SUBSCRIPTION = {
  endpoint: "https://fcm.googleapis.com/fcm/send/abc",
  toJSON: () => ({
    endpoint: "https://fcm.googleapis.com/fcm/send/abc",
    keys: { p256dh: "key", auth: "secret" },
  }),
};

afterEach(() => {
  Reflect.deleteProperty(navigator, "serviceWorker");
});

describe("phone notifications", () => {
  it("reads the server's key", () => {
    expect([...keyBytes("AQID_-8")]).toEqual([1, 2, 3, 255, 239]);
  });

  it("subscribes this browser after the person agrees", async () => {
    const user = userEvent.setup();
    const subscribe = vi.fn(async () => SUBSCRIPTION);
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: {
        ready: Promise.resolve({ pushManager: { getSubscription: async () => null, subscribe } }),
      },
    });
    vi.stubGlobal("PushManager", class {});
    vi.stubGlobal("Notification", { requestPermission: async () => "granted" });
    const sent = fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /me/notifications": { body: { notifications: [], unread: 0, next_older_than_id: null } },
      "GET /me/push": { body: { public_key: "AQID" } },
      "POST /me/push/subscribe": { status: 204 },
    });

    openApp("/notifications");
    await user.click(await screen.findByRole("button", { name: "קבלת התראות במכשיר הזה" }));

    await waitFor(() =>
      expect(sent.find((r) => r.path === "/me/push/subscribe")?.body).toEqual({
        endpoint: SUBSCRIPTION.endpoint,
        p256dh: "key",
        auth: "secret",
      }),
    );
    expect(subscribe).toHaveBeenCalled();
  });
});
