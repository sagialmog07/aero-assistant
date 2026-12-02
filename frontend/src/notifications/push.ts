/** Subscribing this browser to phone notifications. */
import { api, unwrap } from "../api/client";

export function pushSupported(): boolean {
  return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  const worker = await navigator.serviceWorker.ready;
  return worker.pushManager.getSubscription();
}

/** The server's key arrives as URL-safe base64; the browser wants bytes. */
export function keyBytes(key: string): Uint8Array<ArrayBuffer> {
  const padded = key.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (key.length % 4)) % 4);
  return Uint8Array.from(atob(padded), (letter) => letter.charCodeAt(0));
}

export async function turnOn(key: string): Promise<"on" | "denied"> {
  if ((await Notification.requestPermission()) !== "granted") return "denied";
  const worker = await navigator.serviceWorker.ready;
  const subscription = await worker.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: keyBytes(key),
  });
  const { endpoint, keys } = subscription.toJSON();
  await unwrap(
    api.POST("/me/push/subscribe", {
      body: { endpoint: endpoint!, p256dh: keys!.p256dh!, auth: keys!.auth! },
    }),
  );
  return "on";
}

export async function turnOff(): Promise<"off"> {
  const subscription = await currentSubscription();
  if (subscription) {
    await unwrap(api.POST("/me/push/unsubscribe", { body: { endpoint: subscription.endpoint } }));
    await subscription.unsubscribe();
  }
  return "off";
}
