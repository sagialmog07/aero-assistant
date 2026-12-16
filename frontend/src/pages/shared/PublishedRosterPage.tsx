import { Alert, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { IconInfoCircle } from "@tabler/icons-react";
import { useParams } from "react-router";

import { useMe } from "../../auth/session";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";
import { ShiftColumns } from "../../weeks/ShiftColumns";
import { usePublishedWeek } from "../../weeks/publishedWeek";
import { ShiftReadCard } from "../../weeks/ShiftReadCard";
import { WeekNav } from "../../weeks/WeekNav";
import { useWeekView } from "../../weeks/weekView";
import { WeekViewSwitch } from "../../weeks/WeekViewSwitch";
import { formatDayHeader, formatWeekRange, israelDay, toLocalDate, weekDays, weekFrom } from "../../weeks/weekDates";

type ShiftOut = components["schemas"]["ShiftOut"];

export function PublishedRosterPage() {
  const me = useMe();
  const { which } = useParams<{ which: string }>();
  const weekStart = weekFrom(which, "current");
  const [view, setView] = useWeekView();

  const { publication: publicationQuery, shifts: shiftsQuery } = usePublishedWeek(
    weekStart,
    !!me.data,
  );

  const days = weekDays(weekStart);
  const shifts = shiftsQuery.data ?? [];

  function shiftsForDay(day: Date): ShiftOut[] {
    const dayStr = toLocalDate(day);
    return shifts
      .filter((s) => israelDay(s.report_at) === dayStr)
      .sort((a, b) => new Date(a.report_at).getTime() - new Date(b.report_at).getTime());
  }

  return (
    // The columns need the whole width.
    <Stack maw={view === "columns" ? undefined : 900} miw={0}>
      {/* The bar keeps one width in both views, so switching does not move it. */}
      <Stack maw={900} w="100%" gap="md" data-bar>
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

      <Group justify="space-between">
        <WeekNav weekStart={weekStart} to={(segment) => `/weeks/${segment}/roster`} />
        <WeekViewSwitch view={view} onChange={setView} />
      </Group>
      </Stack>

      {publicationQuery.isLoading && <Loader size="sm" />}

      {publicationQuery.data === null && (
        <Alert icon={<IconInfoCircle size={16} />} color="blue" variant="light">
          הסידור לשבוע זה טרם פורסם
        </Alert>
      )}

      <ErrorNote error={shiftsQuery.error} />
      {shiftsQuery.isLoading && <Loader size="sm" />}

      {publicationQuery.data != null && view === "columns" && (
        <ShiftColumns weekStart={weekStart} shifts={shifts} highlight={me.data?.employee_id} />
      )}

      {publicationQuery.data != null &&
        view === "list" &&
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
