import { Alert, Badge, Button, Card, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { OrbiterPlaneIcon } from "../../brand/aircraft/icons";
import { api, unwrap } from "../../api/client";
import { isManager, useMe } from "../../auth/session";
import { ErrorNote } from "../../layout/ErrorNote";
import { RosterGrid } from "../../weeks/RosterGrid";
import { TodayBoard } from "./TodayBoard";
import { WeekNotes } from "./WeekNotes";
import { formatTime, roleName } from "../../weeks/shiftText";
import { currentWeekStart, formatDayHeader, formatWeekRange, israelDay, localDay, nextWeekStart } from "../../weeks/weekDates";

export function HomePage() {
  const { data: me } = useMe();
  if (!me) return null;
  return (
    <Stack>
      <Group gap="xs">
        <OrbiterPlaneIcon />
        <Title order={2}>שלום {me.first_name}</Title>
      </Group>
      <TodayBoard />
      <WeekNotes manager={isManager(me)} />
      {isManager(me) ? <ManagerHome /> : <WorkerHome />}
    </Stack>
  );
}

/** This week's roster, what is missing in it, and who has sent next week. */
function ManagerHome() {
  const week = currentWeekStart();
  const shifts = useQuery({
    queryKey: ["shifts", week],
    queryFn: () =>
      unwrap(api.GET("/weeks/{week_start}/shifts", { params: { path: { week_start: week } } })),
  });
  const next = nextWeekStart();
  const status = useQuery({
    queryKey: ["week-status", next],
    queryFn: () =>
      unwrap(api.GET("/weeks/{week_start}/status", { params: { path: { week_start: next } } })),
  });
  const missing = (shifts.data ?? [])
    .filter((shift) => !shift.cancellation)
    .reduce((sum, shift) => sum + shift.positions.filter((p) => p.missing).length, 0);

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>שבוע נוכחי: {formatWeekRange(week)}</Title>
        <Button component={Link} viewTransition to="/weeks/current/plan" variant="light" size="compact-sm">
          לתכנון השבוע
        </Button>
      </Group>
      <Group gap="xs">
        {shifts.data && (
          <Badge size="lg" variant="light" color={missing > 0 ? "red" : "green"}>
            {missing > 0 ? `עמדות חסרות: ${missing}` : "אין עמדות חסרות"}
          </Badge>
        )}
        {status.data && (
          <Badge
            size="lg"
            variant="light"
            component={Link}
            viewTransition
            to="/weeks/next/constraints"
            style={{ cursor: "pointer" }}
          >
            לשבוע הבא שלחו {status.data.submitted_count}/{status.data.expected_count}
          </Badge>
        )}
      </Group>
      <ErrorNote error={shifts.error ?? status.error} />
      {shifts.isLoading && <Loader size="sm" />}
      {shifts.data && <RosterGrid weekStart={week} shifts={shifts.data} />}
    </Stack>
  );
}

/** The worker's coming shifts, from published rosters. */
function WorkerHome() {
  const shifts = useQuery({
    queryKey: ["my-shifts", "home"],
    queryFn: () => unwrap(api.GET("/me/assignments", { params: { query: { limit: 30 } } })),
  });
  const [openedAt] = useState(() => Date.now());
  // The list comes newest first; what is coming reads soonest first.
  const coming = (shifts.data?.shifts ?? [])
    .filter((shift) => new Date(shift.end_at).getTime() > openedAt)
    .reverse();

  return (
    <Stack maw={700}>
      <Title order={3}>המשמרות הקרובות שלי</Title>
      <ErrorNote error={shifts.error} />
      {shifts.isLoading && <Loader size="sm" />}
      {shifts.isSuccess && coming.length === 0 && (
        <Alert variant="light" color="gray">
          אין לכם משמרות קרובות בסידורים שפורסמו
        </Alert>
      )}
      {coming.map((shift) => (
        <Card key={shift.shift_id} withBorder p="sm">
          <Text size="sm" fw={600}>
            {formatDayHeader(localDay(israelDay(shift.report_at)))}
          </Text>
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
      ))}
      <Group gap="xs">
        <Button component={Link} viewTransition to="/weeks/current/roster" variant="light" size="compact-sm">
          הסידור של השבוע
        </Button>
        <Button component={Link} viewTransition to="/me/weeks/next" variant="subtle" size="compact-sm">
          האילוצים לשבוע הבא
        </Button>
      </Group>
    </Stack>
  );
}
