import { Alert, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { IconInfoCircle } from "@tabler/icons-react";
import { useState } from "react";
import { useParams } from "react-router";

import { useMe } from "../../auth/session";
import { ErrorNote } from "../../layout/ErrorNote";
import { AskSwapModal } from "../../swaps/AskSwapModal";
import type { components } from "../../api/schema";
import { usePublishedWeek } from "../../weeks/publishedWeek";
import { wasOn } from "../../weeks/cancelText";
import { ShiftColumns } from "../../weeks/ShiftColumns";
import { ShiftReadCard } from "../../weeks/ShiftReadCard";
import { formatDuration } from "../../weeks/siteTimes";
import {
  formatDayHeader,
  formatWeekRange,
  israelDay,
  toLocalDate,
  weekDays,
  weekFrom,
} from "../../weeks/weekDates";
import { WeekNav } from "../../weeks/WeekNav";
import { useWeekView } from "../../weeks/weekView";
import { WeekViewSwitch } from "../../weeks/WeekViewSwitch";

/** A published week with only the shifts the user is on. */
export function MyShiftsPage() {
  const me = useMe();
  const { which } = useParams<{ which: string }>();
  const weekStart = weekFrom(which, "current");
  const [view, setView] = useWeekView();
  const [swapping, setSwapping] = useState<
    components["schemas"]["ShiftOut"] | null
  >(null);
  const { publication, shifts } = usePublishedWeek(weekStart, !!me.data);

  const myId = me.data?.employee_id;
  // Also the cancelled ones the user was on, marked, so they know and can be paid for it.
  const mine = (shifts.data ?? [])
    .filter((s) => wasOn(s, myId))
    .sort((a, b) => Date.parse(a.report_at) - Date.parse(b.report_at));
  const held = mine.filter((s) => !s.cancellation);
  const minutes = held.reduce(
    (sum, s) =>
      sum +
      Math.round((Date.parse(s.end_at) - Date.parse(s.report_at)) / 60_000),
    0,
  );
  const days = weekDays(weekStart)
    .map((day) => ({
      day,
      on: mine.filter((s) => israelDay(s.report_at) === toLocalDate(day)),
    }))
    .filter(({ on }) => on.length > 0);

  return (
    <Stack maw={view === "columns" ? undefined : 900} miw={0}>
      <Title order={2}>המשמרות שלי — {formatWeekRange(weekStart)}</Title>

      <Group justify="space-between">
        <WeekNav
          weekStart={weekStart}
          to={(segment) => `/weeks/${segment}/mine`}
        />
        <WeekViewSwitch view={view} onChange={setView} />
      </Group>

      {(publication.isLoading || shifts.isLoading) && <Loader size="sm" />}
      <ErrorNote error={shifts.error} />

      {publication.data === null && (
        <Alert icon={<IconInfoCircle size={16} />} color="blue" variant="light">
          הסידור לשבוע זה טרם פורסם
        </Alert>
      )}

      {shifts.data && mine.length === 0 && <Text>אין לך משמרות בשבוע הזה</Text>}

      {mine.length > 0 && (
        <>
          {held.length > 0 && (
            <Text fw={600}>
              {held.length === 1 ? "משמרת אחת" : `${held.length} משמרות`} · סה״כ{" "}
              {formatDuration(minutes)} שעות
            </Text>
          )}
          {view === "columns" ? (
            <ShiftColumns
              weekStart={weekStart}
              shifts={mine}
              highlight={myId}
            />
          ) : (
            days.map(({ day, on }) => (
              <div key={day.toISOString()}>
                <Text size="sm" fw={600} c="dimmed" mt="md" mb="xs">
                  {formatDayHeader(day)}
                </Text>
                <Stack gap="sm">
                  {on.map((shift) => (
                    <ShiftReadCard
                      key={shift.id}
                      shift={shift}
                      highlight={myId}
                      allTimes
                      onSwap={setSwapping}
                    />
                  ))}
                </Stack>
              </div>
            ))
          )}
        </>
      )}
      <AskSwapModal shift={swapping} onClose={() => setSwapping(null)} />
    </Stack>
  );
}
