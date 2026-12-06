import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";

export const draftsKey = (weekStart: string) => ["drafts", weekStart];

export function useDrafts(weekStart: string) {
  return useQuery({
    queryKey: draftsKey(weekStart),
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/drafts", { params: { path: { week_start: weekStart } } }),
      ),
  });
}
