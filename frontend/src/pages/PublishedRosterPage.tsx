import { Alert, Badge, Card, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { IconInfoCircle } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router";

import { api, unwrap } from "../api/client";
import { useMe } from "../auth/session";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import {
  formatDayHeader,
  formatWeekRange,
  weekDays,
  weekStartFor,
} from "../weeks/weekDates";

type ShiftOut = components["schemas"]["ShiftOut"];
type PositionOut = components["schemas"]["PositionOut"];

const PLATFORM: Record<string, string> = { "2c": "2C", "3b": "3B" };
const ROLE: Record<string, string> = { operator: "מפעיל", technician: "טכנאי" };

function roleName(pos: PositionOut): string {
  const base = ROLE[pos.job_role] ?? pos.job_role;
  if (pos.position === 1) {
    return pos.job_role === "operator" ? "מנהל משמרת" : "מוביל טכני";
  }
  return `${base} ${pos.position}`;
}

function formatTime(isoString: string): string {
  return new Date(isoString).toLocaleTimeString("he-IL", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Jerusalem",
  });
}

export function PublishedRosterPage() {
  const me = useMe();
  const { which } = useParams<{ which: string }>();
  const resolved = which === "current" || which === "next" ? which : "current";
  const weekStart = weekStartFor(resolved);

  const publicationQuery = useQuery({
    queryKey: ["publication", weekStart],
    queryFn: async () => {
      const { data, response } = await api.GET("/weeks/{week_start}/publication", {
        params: { path: { week_start: weekStart } },
      });
      if (response.status === 404) return null;
      return data ?? null;
    },
    enabled: !!me.data,
  });

  const shiftsQuery = useQuery({
    queryKey: ["public-shifts", weekStart],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/public-shifts", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    enabled: !!publicationQuery.data,
  });

  const days = weekDays(weekStart);
  const shifts = shiftsQuery.data ?? [];

  function shiftsForDay(day: Date): ShiftOut[] {
    const dayStr = day.toDateString();
    return shifts
      .filter((s) => !s.cancellation && new Date(s.report_at).toDateString() === dayStr)
      .sort((a, b) => new Date(a.report_at).getTime() - new Date(b.report_at).getTime());
  }

  return (
    <Stack maw={900}>
      <Stack gap={4}>
        <Title order={2}>תכנון שבועי — {formatWeekRange(weekStart)}</Title>
        {publicationQuery.data != null && (
          <Text size="xs" c="dimmed">
            פורסם ב-
            {new Date(publicationQuery.data.published_at).toLocaleString("he-IL", {
              timeZone: "Asia/Jerusalem",
            })}
          </Text>
        )}
      </Stack>

      {publicationQuery.isLoading && <Loader size="sm" />}

      {publicationQuery.data === null && (
        <Alert icon={<IconInfoCircle size={16} />} color="blue" variant="light">
          הסידור לשבוע זה טרם פורסם
        </Alert>
      )}

      <ErrorNote error={shiftsQuery.error} />
      {shiftsQuery.isLoading && <Loader size="sm" />}

      {publicationQuery.data != null &&
        days.map((day) => {
          const dayShifts = shiftsForDay(day);
          return (
            <div key={day.toISOString()}>
              <Text size="sm" fw={600} c="dimmed" mt="md" mb="xs">
                {formatDayHeader(day)}
              </Text>
              {dayShifts.length === 0 ? (
                <Text size="sm" c="dimmed" ps="sm">
                  אין משמרות
                </Text>
              ) : (
                <Stack gap="sm">
                  {dayShifts.map((shift) => (
                    <ShiftReadCard key={shift.id} shift={shift} />
                  ))}
                </Stack>
              )}
            </div>
          );
        })}
    </Stack>
  );
}

function ShiftReadCard({ shift }: { shift: ShiftOut }) {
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

      <Stack gap={6}>
        {shift.positions.map((pos) => (
          <ReadPositionRow key={pos.slot_id} pos={pos} />
        ))}
      </Stack>
    </Card>
  );
}

function ReadPositionRow({ pos }: { pos: PositionOut }) {
  return (
    <Group justify="space-between" gap="xs" wrap="nowrap" ps="xs">
      <Text size="sm" c="dimmed" style={{ minWidth: 120 }}>
        {roleName(pos)}:
      </Text>
      {pos.person ? (
        <Text size="sm" style={{ flex: 1 }}>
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
