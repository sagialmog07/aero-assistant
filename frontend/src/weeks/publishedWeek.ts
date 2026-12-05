import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";

/** A week as employees see it: when it was published, and its shifts once it was. */
export function usePublishedWeek(weekStart: string, enabled: boolean) {
  const publication = useQuery({
    queryKey: ["publication", weekStart],
    queryFn: async () => {
      const { data, response } = await api.GET("/weeks/{week_start}/publication", {
        params: { path: { week_start: weekStart } },
      });
      if (response.status === 404) return null;
      return data ?? null;
    },
    enabled,
  });

  const shifts = useQuery({
    queryKey: ["public-shifts", weekStart],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/public-shifts", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    enabled: !!publication.data,
  });

  return { publication, shifts };
}
