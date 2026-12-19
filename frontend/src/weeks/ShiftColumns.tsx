import { SwapBadge } from "../swaps/SwapBadge";
import { LodgingBadge, LodgingToggle } from "./LodgingControls";
import { ActionIcon, Badge, Box, Button, Group, Paper, Stack, Text, Tooltip } from "@mantine/core";
import { IconUserMinus } from "@tabler/icons-react";

import type { components } from "../api/schema";
import { CancelBadge, CancelledName } from "./Cancellation";
import { DraftActions, DraftBadge } from "./DraftShift";
import { ScrambleBadge } from "./ScrambleBadge";
import { cancelledWorker } from "./cancelText";
import { formatTime, roleName, SEQUENCE, textOn } from "./shiftText";
import { formatDuration } from "./siteTimes";
import { formatDayHeader, israelDay, toLocalDate, weekDays } from "./weekDates";

type ShiftOut = components["schemas"]["ShiftOut"];
type PositionOut = components["schemas"]["PositionOut"];
type JobRole = PositionOut["job_role"];

const COLUMN_WIDTH = 190;
const DAY_LINE = "3px solid var(--mantine-color-dimmed)";
const ROLES: JobRole[] = ["operator", "technician"];

export interface ColumnActions {
  /** Absent when the week is only for reading. */
  onAssign?: (shift: ShiftOut, position: PositionOut) => void;
  onRemove?: (shift: ShiftOut, position: PositionOut) => void;
  /** A manager's: give the person on a position a paid room, or take it back. */
  onLodging?: (shift: ShiftOut, position: PositionOut, lodging: boolean) => void;
  /** A manager's: cancel a shift, and take a cancelled one off the weekly plan. */
  onCancel?: (shift: ShiftOut) => void;
  onHide?: (shift: ShiftOut) => void;
  /** A manager's: who is free for a scramble shift. */
  onFree?: (shift: ShiftOut) => void;
  /** Marks this person's own places. */
  highlight?: number | null;
}

/**
 * A week the way the department's sheet shows it: a column for each shift, grouped by
 * day, the whole week in one row that scrolls sideways.
 */
export function ShiftColumns({
  weekStart,
  shifts,
  ...actions
}: { weekStart: string; shifts: ShiftOut[] } & ColumnActions) {
  // Every column gets as many rows for a role as the largest crew, so the rows line up.
  const rows = ROLES.map((role) => ({
    role,
    count: Math.max(0, ...shifts.map((s) => crew(s, role).length)),
  }));

  return (
    <Box style={{ overflowX: "auto" }} pb="sm">
      <Group align="stretch" wrap="nowrap" gap={0} w="max-content">
        {weekDays(weekStart).map((day, index) => {
          const found = shifts
            .filter((s) => israelDay(s.report_at) === toLocalDate(day))
            .sort((a, b) => Date.parse(a.report_at) - Date.parse(b.report_at));
          const title = formatDayHeader(day);
          return (
            <Stack
              key={title}
              gap={6}
              px="sm"
              role="group"
              aria-label={title}
              style={{ borderInlineStart: index === 0 ? undefined : DAY_LINE }}
            >
              <Text
                size="sm"
                fw={800}
                ta="center"
                pb={4}
                style={{ borderBottom: "2px solid var(--mantine-color-default-border)" }}
              >
                {title}
              </Text>
              <Group align="stretch" wrap="nowrap" gap={4}>
                {found.length === 0 && (
                  <Text size="xs" c="dimmed" ta="center" w={90}>
                    אין משמרות
                  </Text>
                )}
                {found.map((shift) => (
                  <ShiftColumn key={shift.id} shift={shift} rows={rows} {...actions} />
                ))}
              </Group>
            </Stack>
          );
        })}
      </Group>
    </Box>
  );
}

function crew(shift: ShiftOut, role: JobRole): PositionOut[] {
  return shift.positions
    .filter((p) => p.job_role === role)
    .sort((a, b) => a.position - b.position);
}

function ShiftColumn({
  shift,
  rows,
  ...actions
}: { shift: ShiftOut; rows: { role: JobRole; count: number }[] } & ColumnActions) {
  const minutes = Math.round((Date.parse(shift.end_at) - Date.parse(shift.report_at)) / 60_000);
  const times = [
    ["הגעה למשרד", formatTime(shift.report_at)],
    ["המראה", formatTime(shift.takeoff_at)],
    ["נחיתה", formatTime(shift.landing_at)],
    ["סיום", formatTime(shift.end_at)],
    ["סה״כ שעות", formatDuration(minutes)],
  ] as const;

  // The tool's color heads the column and frames it; a cancelled shift is framed in red.
  const color = shift.tool_color;
  const cancelled = shift.cancellation !== null;
  const { onCancel, onHide, onFree } = actions;

  return (
    <Paper
      withBorder
      w={COLUMN_WIDTH}
      style={{
        overflow: "hidden",
        border: `2px solid ${cancelled ? "var(--mantine-color-red-6)" : color}`,
      }}
      role="article"
      aria-label={`${shift.tool_name} ${shift.location} ${formatTime(shift.report_at)}`}
    >
      <Box bg={color} c={textOn(color)} p={6} data-tool={shift.tool_id}>
        <Text size="sm" fw={700} ta="center">
          {shift.tool_name}
        </Text>
        <Text size="xs" fw={600} ta="center">
          רצף {SEQUENCE[shift.sequence_type]}
        </Text>
        <Text size="xs" ta="center">
          מס״ד {shift.id}
        </Text>
      </Box>
      <Stack gap={4} p={6}>
        <ScrambleBadge shift={shift} fullWidth />
        <DraftBadge shift={shift} fullWidth />
        <CancelBadge shift={shift} fullWidth />
        {rows.map(({ role, count }) => {
          const people = crew(shift, role);
          return Array.from({ length: count }, (_, i) => (
            <PositionCell key={`${role}-${i}`} shift={shift} position={people[i]} {...actions} />
          ));
        })}

        <Box mt={4}>
          {times.map(([label, value]) => (
            <Field key={label} label={label} value={value} />
          ))}
        </Box>
        <Field label="אתר" value={shift.location} />

        <Box>
          <Text size="xs" c="dimmed">
            רכבים
          </Text>
          {shift.vehicles.length === 0 && <NoVehicle />}
          {shift.vehicles.map((vehicle) =>
            vehicle.vehicle_name === null ? (
              <NoVehicle key={vehicle.id} />
            ) : (
              <Box key={vehicle.id}>
                <Text size="xs">{vehicle.vehicle_name}</Text>
                {vehicle.note && (
                  <Text size="xs" c="dimmed">
                    {vehicle.note}
                  </Text>
                )}
              </Box>
            ),
          )}
        </Box>

        <Field label="פרויקט" value={shift.project_number ?? "—"} />
        {shift.notes && (
          <Box>
            <Text size="xs" c="dimmed">
              הערות
            </Text>
            <Text size="xs" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
              {shift.notes}
            </Text>
          </Box>
        )}
        {shift.is_scramble && !cancelled && onFree && (
          <Button size="compact-xs" variant="light" color="orange" onClick={() => onFree(shift)}>
            מי פנוי
          </Button>
        )}
        {cancelled && onHide && (
          <Button size="compact-xs" variant="light" color="red" onClick={() => onHide(shift)}>
            הורד מהשבועית
          </Button>
        )}
        {onCancel && <DraftActions shift={shift} />}
        {!cancelled && !shift.is_draft && onCancel && (
          <Button size="compact-xs" variant="subtle" color="orange" onClick={() => onCancel(shift)}>
            בטל משמרת
          </Button>
        )}
      </Stack>
    </Paper>
  );
}

function PositionCell({
  shift,
  position,
  onAssign,
  onRemove,
  onLodging,
  highlight,
}: { shift: ShiftOut; position: PositionOut | undefined } & ColumnActions) {
  const height = 40;
  // A smaller crew than the week's largest: an empty row keeps the columns level.
  if (!position) return <Box h={height} />;
  const { person } = position;
  const before = cancelledWorker(shift, position);
  const own =
    highlight != null &&
    ((person !== null && person.employee_id === highlight) || before?.employee_id === highlight);

  return (
    <Box
      mih={height}
      px={4}
      bg={own ? "yellow.2" : undefined}
      c={own ? "black" : undefined}
      data-own={own || undefined}
    >
      <Text size="xs" c={own ? "black" : "dimmed"}>
        {roleName(position.job_role, position.position)}
      </Text>
      {shift.cancellation ? (
        <CancelledName shift={shift} position={position} />
      ) : person ? (
        <Group gap={4} wrap="nowrap" justify="space-between">
          <Text size="sm" fw={position.position === 1 ? 700 : 400}>
            {person.first_name} {person.last_name} <LodgingBadge position={position} />{" "}
            <SwapBadge position={position} />
          </Text>
          {onLodging && (
            <LodgingToggle
              position={position}
              onToggle={(lodging) => onLodging(shift, position, lodging)}
            />
          )}
          {onRemove && (
            <Tooltip label="הסר מהמשמרת">
              <ActionIcon
                size="xs"
                variant="subtle"
                color="red"
                aria-label="הסר מהמשמרת"
                onClick={() => onRemove(shift, position)}
              >
                <IconUserMinus size={14} />
              </ActionIcon>
            </Tooltip>
          )}
        </Group>
      ) : position.missing && onAssign ? (
        <Button
          size="compact-xs"
          color="red"
          variant="light"
          fullWidth
          onClick={() => onAssign(shift, position)}
        >
          חסר
        </Button>
      ) : position.missing ? (
        <Badge color="red" variant="light" fullWidth>
          חסר
        </Badge>
      ) : (
        <Text size="sm">—</Text>
      )}
    </Box>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <Group gap={4} justify="space-between" wrap="nowrap" align="flex-start">
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text size="xs" fw={500} ta="end">
        {value}
      </Text>
    </Group>
  );
}

function NoVehicle() {
  return (
    <Text size="xs" c="red">
      רכב לא נבחר
    </Text>
  );
}
