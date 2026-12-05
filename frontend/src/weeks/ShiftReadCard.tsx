import { Badge, Card, Group, Stack, Text } from "@mantine/core";

import type { components } from "../api/schema";
import { ShiftExtras } from "./ShiftExtras";
import { formatTime, PLATFORM, roleName } from "./shiftText";

type ShiftOut = components["schemas"]["ShiftOut"];
type PositionOut = components["schemas"]["PositionOut"];

/** A shift in a list, for reading only. */
export function ShiftReadCard({
  shift,
  highlight,
  allTimes = false,
}: {
  shift: ShiftOut;
  /** Marks this person's own place. */
  highlight?: number | null;
  /** Also takeoff and landing. */
  allTimes?: boolean;
}) {
  return (
    <Card withBorder p="sm">
      <Group justify="space-between" mb="sm" wrap="nowrap">
        <Group gap="xs">
          <Text fw={600} size="sm">
            {formatTime(shift.report_at)}–{formatTime(shift.end_at)}
          </Text>
          <Badge size="sm" variant="light">
            {PLATFORM[shift.platform] ?? shift.platform}
          </Badge>
        </Group>
        <Text size="sm" c="dimmed" truncate style={{ maxWidth: 200 }}>
          {shift.location}
        </Text>
      </Group>

      {allTimes && (
        <Text size="sm" mb="xs">
          הגעה למשרד {formatTime(shift.report_at)} · המראה {formatTime(shift.takeoff_at)} · נחיתה{" "}
          {formatTime(shift.landing_at)} · סיום {formatTime(shift.end_at)}
        </Text>
      )}

      <Stack gap={6}>
        {shift.positions.map((pos) => (
          <ReadPositionRow
            key={pos.slot_id}
            pos={pos}
            own={pos.person !== null && pos.person.employee_id === highlight}
          />
        ))}
      </Stack>
      <ShiftExtras shift={shift} />
    </Card>
  );
}

function ReadPositionRow({ pos, own }: { pos: PositionOut; own: boolean }) {
  return (
    <Group
      justify="space-between"
      gap="xs"
      wrap="nowrap"
      ps="xs"
      bg={own ? "yellow.2" : undefined}
      c={own ? "black" : undefined}
      data-own={own || undefined}
    >
      <Text size="sm" c={own ? "black" : "dimmed"} style={{ minWidth: 120 }}>
        {roleName(pos.job_role, pos.position)}:
      </Text>
      {pos.person ? (
        <Text size="sm" fw={own ? 700 : 400} style={{ flex: 1 }}>
          {pos.person.first_name} {pos.person.last_name}
        </Text>
      ) : pos.missing ? (
        <Badge color="red" variant="light" style={{ flex: 1 }}>
          חסר
        </Badge>
      ) : (
        <Text size="sm" c="dimmed">
          —
        </Text>
      )}
    </Group>
  );
}
