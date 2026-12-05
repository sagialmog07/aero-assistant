import { Badge } from "@mantine/core";

import type { components } from "../api/schema";

type ShiftOut = components["schemas"]["ShiftOut"];

/** Red when a shift has no vehicle, or a place for one that was never chosen. */
export function NoVehicleBadge({ shift }: { shift: ShiftOut }) {
  const missing = shift.vehicles.length === 0 || shift.vehicles.some((v) => v.vehicle_id === null);
  return missing ? (
    <Badge size="sm" color="red" variant="light">
      רכב לא נבחר
    </Badge>
  ) : null;
}
