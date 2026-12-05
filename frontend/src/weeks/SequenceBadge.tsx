import { Badge } from "@mantine/core";

import type { components } from "../api/schema";
import { SEQUENCE } from "./shiftText";

/** Whether the shift is an air sequence or a ground one. */
export function SequenceBadge({ shift }: { shift: components["schemas"]["ShiftOut"] }) {
  return (
    <Badge size="sm" variant="outline" color={shift.sequence_type === "ground" ? "teal" : "blue"}>
      {SEQUENCE[shift.sequence_type]}
    </Badge>
  );
}
