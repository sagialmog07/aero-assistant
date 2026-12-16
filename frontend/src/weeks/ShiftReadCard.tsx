import { Badge, Button, Card, Group, Stack, Text } from "@mantine/core";

import { useState } from "react";

import type { components } from "../api/schema";
import { CancelBadge, CancelledName } from "./Cancellation";
import { SwapBadge } from "../swaps/SwapBadge";
import { LodgingBadge } from "./LodgingControls";
import { ScrambleBadge } from "./ScrambleBadge";
import { cancelledWorker } from "./cancelText";
import { ShiftExtras } from "./ShiftExtras";
import { formatTime, roleName } from "./shiftText";

type ShiftOut = components["schemas"]["ShiftOut"];
type PositionOut = components["schemas"]["PositionOut"];

/** A shift in a list, for reading only. */
export function ShiftReadCard({
  shift,
  highlight,
  allTimes = false,
  onSwap,
}: {
  shift: ShiftOut;
  /** Marks this person's own place. */
  highlight?: number | null;
  /** Also takeoff and landing. */
  allTimes?: boolean;
  /** Offers the person on their own future position to ask for a replacement. */
  onSwap?: (shift: ShiftOut) => void;
}) {
  return (
    <Card
      withBorder
      p="sm"
      style={
        shift.cancellation
          ? { borderColor: "var(--mantine-color-red-6)" }
          : undefined
      }
    >
      <Group justify="space-between" mb="sm" wrap="nowrap">
        <Group gap="xs">
          <Text fw={600} size="sm">
            <span dir="ltr">{formatTime(shift.report_at)}–{formatTime(shift.end_at)}</span>
          </Text>
          <Badge size="sm" variant="light">
            {shift.tool_name}
          </Badge>
          <ScrambleBadge shift={shift} />
          <CancelBadge shift={shift} />
          <Text size="xs" c="dimmed">
            מס״ד {shift.id}
          </Text>
        </Group>
        <Text size="sm" c="dimmed" truncate style={{ maxWidth: 200 }}>
          {shift.location}
        </Text>
      </Group>

      {allTimes && (
        <Text size="sm" mb="xs">
          הגעה למשרד {formatTime(shift.report_at)} · המראה{" "}
          {formatTime(shift.takeoff_at)} · נחיתה {formatTime(shift.landing_at)}{" "}
          · סיום {formatTime(shift.end_at)}
        </Text>
      )}

      <Stack gap={6}>
        {shift.positions.map((pos) => (
          <ReadPositionRow
            key={pos.slot_id}
            shift={shift}
            pos={pos}
            onSwap={onSwap}
            own={
              highlight != null &&
              (pos.person?.employee_id ??
                cancelledWorker(shift, pos)?.employee_id) === highlight
            }
          />
        ))}
      </Stack>
      <ShiftExtras shift={shift} />
    </Card>
  );
}

function ReadPositionRow({
  shift,
  pos,
  own,
  onSwap,
}: {
  shift: ShiftOut;
  pos: PositionOut;
  own: boolean;
  onSwap?: (shift: ShiftOut) => void;
}) {
  const [openedAt] = useState(() => Date.now());
  const canAsk =
    own &&
    onSwap &&
    !shift.cancellation &&
    !pos.swap_requested &&
    Date.parse(shift.report_at) > openedAt;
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
      {shift.cancellation ? (
        <CancelledName shift={shift} position={pos} />
      ) : pos.person ? (
        <Text size="sm" fw={own ? 700 : 400} style={{ flex: 1 }}>
          {pos.person.first_name} {pos.person.last_name}{" "}
          <LodgingBadge position={pos} /> <SwapBadge position={pos} />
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
      {canAsk && (
        <Button
          size="compact-xs"
          variant="light"
          color="dark"
          onClick={() => onSwap(shift)}
        >
          בקשת חילוף
        </Button>
      )}
    </Group>
  );
}
