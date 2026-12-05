import { Stack, Text } from "@mantine/core";

import type { components } from "../api/schema";
import { SEQUENCE } from "./shiftText";

type ShiftOut = components["schemas"]["ShiftOut"];

/** A shift's sequence type, vehicles with their notes, project number and notes, as lines. */
export function ShiftExtras({ shift }: { shift: ShiftOut }) {
  const vehicles = shift.vehicles.flatMap((v) =>
    v.vehicle_name === null ? [] : [v.note ? `${v.vehicle_name} (${v.note})` : v.vehicle_name],
  );
  return (
    <Stack gap={2} mt="xs">
      <Text size="xs">סוג רצף: {SEQUENCE[shift.sequence_type]}</Text>
      {vehicles.length > 0 && <Text size="xs">רכבים: {vehicles.join(", ")}</Text>}
      {shift.project_number && <Text size="xs">פרויקט: {shift.project_number}</Text>}
      {shift.notes && (
        <Text size="xs" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
          הערות: {shift.notes}
        </Text>
      )}
    </Stack>
  );
}
