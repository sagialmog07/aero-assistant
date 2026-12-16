import { useQuery } from "@tanstack/react-query";

import { api, isProblem, unwrap } from "../api/client";

/**
 * Who fits a missing position (the staffing-suggestions add-on). `off` is true when the
 * add-on is switched off on the server: the request does not exist there.
 */
export function useCandidates(shiftId: number, slotId: number) {
  const query = useQuery({
    queryKey: ["candidates", shiftId, slotId],
    queryFn: () =>
      unwrap(
        api.GET("/staffing-suggestions/shifts/{shift_id}/positions/{slot_id}", {
          params: { path: { shift_id: shiftId, slot_id: slotId } },
        }),
      ),
    retry: false,
  });
  return { ...query, off: isProblem(query.error, "not_found") };
}
