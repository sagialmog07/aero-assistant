import { SwapBadge } from "../swaps/SwapBadge";
import { LodgingBadge } from "./LodgingControls";
import { Badge, Card, Group, SimpleGrid, Stack, Text } from "@mantine/core";

import type { components } from "../api/schema";
import { CancelBadge, CancelledName } from "./Cancellation";
import { DraftBadge } from "./DraftShift";
import { ScrambleBadge } from "./ScrambleBadge";
import { SequenceBadge } from "./SequenceBadge";
import { formatTime, roleName } from "./shiftText";
import { formatDayHeader, israelDay, toLocalDate, weekDays } from "./weekDates";

type ShiftOut = components["schemas"]["ShiftOut"];

/** A week to look at: a column for each day, and in it each shift with its crew. */
export function RosterGrid({ weekStart, shifts }: { weekStart: string; shifts: ShiftOut[] }) {
  return (
    // Seven columns only where there is room; on a phone the days follow one another.
    <SimpleGrid cols={{ base: 1, sm: 2, lg: 4, xl: 7 }} spacing="xs">
      {weekDays(weekStart).map((day) => {
        const found = shifts
          .filter((s) => israelDay(s.report_at) === toLocalDate(day))
          .sort((a, b) => a.report_at.localeCompare(b.report_at));
        return (
          <Stack key={day.toISOString()} gap="xs">
            <Text size="sm" fw={600} c="dimmed">
              {formatDayHeader(day)}
            </Text>
            {found.length === 0 && (
              <Text size="xs" c="dimmed">
                אין משמרות
              </Text>
            )}
            {found.map((shift) => (
              <ShiftCell key={shift.id} shift={shift} />
            ))}
          </Stack>
        );
      })}
    </SimpleGrid>
  );
}

function ShiftCell({ shift }: { shift: ShiftOut }) {
  return (
    <Card
      withBorder
      p="xs"
      style={shift.cancellation ? { borderColor: "var(--mantine-color-red-6)" } : undefined}
    >
      <Group gap={6} mb={4}>
        <Badge size="sm" variant="light">
          {shift.tool_name}
        </Badge>
        <SequenceBadge shift={shift} />
        <ScrambleBadge shift={shift} />
        <DraftBadge shift={shift} />
        <CancelBadge shift={shift} />
        <Text size="sm" fw={600} truncate>
          {shift.location}
        </Text>
      </Group>
      <Text size="xs" c="dimmed">
        מס״ד {shift.id} · התייצבות {formatTime(shift.report_at)} · המראה{" "}
        {formatTime(shift.takeoff_at)}
      </Text>
      <Text size="xs" c="dimmed" mb={6}>
        נחיתה {formatTime(shift.landing_at)} · סיום {formatTime(shift.end_at)}
      </Text>
      {shift.positions.map((position) => (
        <Group key={position.slot_id} gap={4} wrap="nowrap">
          <Text size="xs" c="dimmed">
            {roleName(position.job_role, position.position)}:
          </Text>
          {shift.cancellation ? (
            <CancelledName shift={shift} position={position} size="xs" />
          ) : position.person ? (
            <Text size="xs" truncate>
              {position.person.first_name} {position.person.last_name}{" "}
              <LodgingBadge position={position} /> <SwapBadge position={position} />
            </Text>
          ) : position.missing ? (
            <Badge size="xs" color="red" variant="light">
              חסר
            </Badge>
          ) : (
            <Text size="xs" c="dimmed">
              —
            </Text>
          )}
        </Group>
      ))}
    </Card>
  );
}
