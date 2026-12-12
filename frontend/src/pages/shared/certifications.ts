import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";

export type Certification = components["schemas"]["CertificationIn"];
export type JobRole = Certification["job_role"];
export type ToolChoice = { id: number; name: string };

/** The tools in use, and any the person already holds, which may since have been retired. */
export function useToolChoices(
  held: { tool_id: number; tool_name: string }[] = [],
): ToolChoice[] {
  const tools = useQuery({
    queryKey: ["tools", { retired: false }],
    queryFn: () => unwrap(api.GET("/tools", { params: { query: { retired: false } } })),
  });
  const found: ToolChoice[] = (tools.data ?? []).map(({ id, name }) => ({ id, name }));
  for (const { tool_id, tool_name } of held) {
    if (tools.data && !found.some((tool) => tool.id === tool_id)) {
      found.push({ id: tool_id, name: tool_name });
    }
  }
  return found;
}

/** What to send: a certification goes only with a job role the person still holds. */
export function heldWith(
  certifications: Certification[],
  roles: { is_operator: boolean; is_technician: boolean },
): Certification[] {
  return certifications.filter((c) =>
    c.job_role === "operator" ? roles.is_operator : roles.is_technician,
  );
}
