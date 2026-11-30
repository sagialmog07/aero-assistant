/**
 * Who is logged in. The session itself is an httpOnly cookie the page cannot read, so the
 * server is asked (`/auth/me`), and the answer is cached until something changes it.
 */
import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";

export type CurrentUser = components["schemas"]["CurrentUser"];

export const ME = ["me"] as const;

export function useMe() {
  return useQuery({
    queryKey: ME,
    queryFn: () => unwrap(api.GET("/auth/me")),
    // A refused login is an answer, not a hiccup to retry.
    retry: false,
    staleTime: 5 * 60 * 1000,
  });
}

export function isManager(user: CurrentUser): boolean {
  return user.permission_role === "manager";
}
