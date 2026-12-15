import { QueryClient } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { vi } from "vitest";

import { Providers } from "../Providers";
import { routes } from "../routes";

/** The whole app at `path`, as a user would open it. */
export function openApp(path: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <Providers queryClient={queryClient}>
      <RouterProvider router={router} />
    </Providers>,
  );
  return { router, queryClient };
}

type Reply = { status?: number; body?: unknown };

/**
 * Replace the server: `replies` maps "METHOD /path" to an answer. Every request is
 * recorded, so a test can check what was sent.
 */
export function fakeServer(replies: Record<string, Reply | Reply[]>) {
  const sent: { method: string; path: string; query: string; body: unknown }[] = [];
  const fetch = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    const path = url.pathname.replace(/^\/api/, "");
    const key = `${request.method} ${path}`;
    const text = await request.text();
    sent.push({
      method: request.method,
      path,
      query: url.search,
      body: text ? JSON.parse(text) : undefined,
    });
    const found = replies[key];
    const reply = Array.isArray(found) ? found.shift() : found;
    if (!reply) {
      return new Response(JSON.stringify({ code: "not_found" }), { status: 404 });
    }
    const status = reply.status ?? 200;
    const body = status === 204 ? null : JSON.stringify(reply.body ?? {});
    return new Response(body, { status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetch);
  return sent;
}

export const MANAGER = {
  username: "boss",
  employee_id: 1,
  first_name: "רונית",
  last_name: "כהן",
  permission_role: "manager",
  agents_enabled: true,
};

export const WORKER = { ...MANAGER, username: "dana", first_name: "דנה", permission_role: "employee" };
