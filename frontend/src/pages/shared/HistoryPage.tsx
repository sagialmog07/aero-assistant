import { Badge, Button, Card, Group, Loader, Stack, Tabs, Text, Title } from "@mantine/core";
import { DatePickerInput } from "@mantine/dates";
import { IconCalendarTime } from "@tabler/icons-react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { isManager, useMe } from "../../auth/session";
import { formatDateTime } from "../../lib/dates";
import { ErrorNote } from "../../layout/ErrorNote";
import { formatTime, roleName } from "../../weeks/shiftText";
import { formatDayHeader, formatWeekRange, israelDay, localDay, weekOf, weekSegment } from "../../weeks/weekDates";

type MyShift = components["schemas"]["MyShift"];

/** Looking back: past published rosters, and one's own shifts. */
export function HistoryPage() {
  const me = useMe();
  if (!me.data) return <Loader size="sm" />;
  const manager = isManager(me.data);

  return (
    <Stack maw={800}>
      <Group gap="xs">
        <IconCalendarTime aria-hidden size={24} color="var(--mantine-color-orange-6)" />
        <Title order={2}>היסטוריה</Title>
      </Group>
      <Tabs defaultValue={manager ? "weeks" : "mine"}>
        <Tabs.List>
          <Tabs.Tab value="weeks">סידורים שפורסמו</Tabs.Tab>
          <Tabs.Tab value="mine">המשמרות שלי</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="weeks" pt="md">
          <PublishedWeeks manager={manager} />
        </Tabs.Panel>
        <Tabs.Panel value="mine" pt="md">
          <MyShifts />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

function PublishedWeeks({ manager }: { manager: boolean }) {
  const navigate = useNavigate();
  const weeks = useInfiniteQuery({
    queryKey: ["published-weeks"],
    queryFn: ({ pageParam }) =>
      unwrap(api.GET("/published-weeks", { params: { query: { before: pageParam } } })),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.next_before ?? undefined,
  });
  const found = weeks.data?.pages.flatMap((page) => page.weeks) ?? [];

  return (
    <Stack gap="sm">
      {manager && (
        // Any week, also one that was never published.
        <DatePickerInput
          label="קפיצה לשבוע"
          placeholder="בחרו תאריך"
          valueFormat="DD/MM/YYYY"
          maw={260}
          onChange={(date) => date && navigate(`/weeks/${weekSegment(weekOf(date))}/plan`, { viewTransition: true })}
        />
      )}
      <ErrorNote error={weeks.error} />
      {weeks.isLoading && <Loader size="sm" />}
      {weeks.isSuccess && found.length === 0 && (
        <Text size="sm" c="dimmed">
          עדיין לא פורסם אף סידור
        </Text>
      )}
      {found.map((week) => {
        const segment = weekSegment(week.week_start);
        return (
          <Card key={week.week_start} withBorder p="sm">
            <Group justify="space-between">
              <div>
                <Text size="sm" fw={600}>
                  {formatWeekRange(week.week_start)}
                </Text>
                <Text size="xs" c="dimmed">
                  פורסם ב-{formatDateTime(week.published_at)}
                </Text>
              </div>
              <Group gap="xs">
                <Button
                  component={Link}
                  viewTransition
                  to={`/weeks/${segment}/${manager ? "plan" : "roster"}`}
                  size="compact-sm"
                  variant="light"
                >
                  לסידור
                </Button>
                <Button
                  component={Link}
                  viewTransition
                  to={manager ? `/weeks/${segment}/constraints` : `/me/weeks/${segment}`}
                  size="compact-sm"
                  variant="subtle"
                >
                  לאילוצים
                </Button>
              </Group>
            </Group>
          </Card>
        );
      })}
      {weeks.hasNextPage && (
        <Button
          variant="default"
          w="fit-content"
          loading={weeks.isFetchingNextPage}
          onClick={() => weeks.fetchNextPage()}
        >
          שבועות קודמים
        </Button>
      )}
    </Stack>
  );
}

function MyShifts() {
  const shifts = useInfiniteQuery({
    queryKey: ["my-shifts"],
    queryFn: ({ pageParam }) =>
      unwrap(api.GET("/me/assignments", { params: { query: { before: pageParam } } })),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.next_before ?? undefined,
  });
  const found = shifts.data?.pages.flatMap((page) => page.shifts) ?? [];
  const [openedAt] = useState(() => Date.now());

  return (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        משמרות משבועות שפורסמו, מהחדשה לישנה, עד שנתיים אחורה.
      </Text>
      <ErrorNote error={shifts.error} />
      {shifts.isLoading && <Loader size="sm" />}
      {shifts.isSuccess && found.length === 0 && (
        <Text size="sm" c="dimmed">
          אין משמרות
        </Text>
      )}
      {found.map((shift) => (
        <MyShiftCard
          key={shift.shift_id}
          shift={shift}
          upcoming={new Date(shift.end_at).getTime() > openedAt}
        />
      ))}
      {shifts.hasNextPage && (
        <Button
          variant="default"
          w="fit-content"
          loading={shifts.isFetchingNextPage}
          onClick={() => shifts.fetchNextPage()}
        >
          משמרות קודמות
        </Button>
      )}
    </Stack>
  );
}

function MyShiftCard({ shift, upcoming }: { shift: MyShift; upcoming: boolean }) {
  const day = localDay(israelDay(shift.report_at));
  return (
    <Card withBorder p="sm">
      <Group justify="space-between" mb={4}>
        <Text size="sm" fw={600}>
          {formatDayHeader(day)} {day.getFullYear()}
        </Text>
        {upcoming && (
          <Badge size="sm" color="green" variant="light">
            עתידית
          </Badge>
        )}
      </Group>
      <Group gap="xs">
        <Text size="sm">
          <span dir="ltr">{formatTime(shift.report_at)}–{formatTime(shift.end_at)}</span>
        </Text>
        <Badge size="sm" variant="light">
          {shift.tool_name}
        </Badge>
        <Text size="sm" c="dimmed">
          {shift.location} · {roleName(shift.job_role, shift.position)}
        </Text>
      </Group>
    </Card>
  );
}
