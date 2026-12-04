import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";

// Under the week's "shifts" key, so that every change to the roster (a run, a hand
// assignment, a cancellation) refreshes whether each priority is met.
export const prioritiesKey = (weekStart: string) => ["shifts", weekStart, "priorities"];

export function usePriorities(weekStart: string, enabled: boolean) {
  return useQuery({
    queryKey: prioritiesKey(weekStart),
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/priorities", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    enabled,
  });
}

