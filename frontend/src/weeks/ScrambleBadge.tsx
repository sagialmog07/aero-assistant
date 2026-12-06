import { Badge } from "@mantine/core";

import type { components } from "../api/schema";

/** A shift that was not in the weekly plan and came up suddenly. */
export function ScrambleBadge({
  shift,
  fullWidth,
}: {
  shift: components["schemas"]["ShiftOut"];
  fullWidth?: boolean;
}) {
  if (!shift.is_scramble) return null;
  return (
    <Badge size="sm" color="orange" variant="filled" fullWidth={fullWidth}>
      הזנקה
    </Badge>
  );
}
