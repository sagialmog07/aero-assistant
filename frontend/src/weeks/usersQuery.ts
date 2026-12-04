import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";

type User = components["schemas"]["User"];

/** Everyone approved, for choosing a person: on the assign dialog and the priorities form. */
export function useAllUsers() {
  return useQuery({
    queryKey: ["users-all"],
    queryFn: () => loadAllUsers(),
    staleTime: 60_000,
  });
}

/** Every page of the users list. */
async function loadAllUsers(): Promise<User[]> {
  const result: User[] = [];
  let afterId: number | undefined = undefined;
  for (;;) {
    const page: components["schemas"]["UserPage"] = await unwrap(
      api.GET("/users", {
        params: { query: { limit: 100, after_id: afterId } },
      }),
    );
    result.push(...page.users);
    if (page.next_after_id == null) break;
    afterId = page.next_after_id;
  }
  return result;
}
