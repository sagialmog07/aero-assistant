import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";

// Under the week's "shifts" key, so that every change to the roster, which already refreshes
// the shifts, refreshes this list too.
export const shortfallsKey = (weekStart: string) => ["shifts", weekStart, "shortfalls"];

export function useShortfalls(weekStart: string, enabled: boolean) {
  return useQuery({
    queryKey: shortfallsKey(weekStart),
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/shortfalls", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    enabled,
  });
}
