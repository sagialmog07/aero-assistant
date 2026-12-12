import { Checkbox } from "@mantine/core";

import type { Certification, JobRole, ToolChoice } from "../shared/certifications";

/** A checkbox for each tool: may this person fly it in this job role. */
export function CertificationBoxes({
  role,
  tools,
  value,
  onChange,
}: {
  role: JobRole;
  tools: ToolChoice[];
  value: Certification[];
  onChange: (certifications: Certification[]) => void;
}) {
  const is = (c: Certification, toolId: number) => c.tool_id === toolId && c.job_role === role;
  return tools.map((tool) => (
    <Checkbox
      key={tool.id}
      label={`הסמכה ${tool.name}`}
      checked={value.some((c) => is(c, tool.id))}
      onChange={(event) => {
        const others = value.filter((c) => !is(c, tool.id));
        onChange(
          event.currentTarget.checked ? [...others, { tool_id: tool.id, job_role: role }] : others,
        );
      }}
    />
  ));
}
