import { Badge, Card, Group, Stack, Text, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { PLATFORM, roleName } from "./shiftText";
import { formatDayHeader, localDay } from "./weekDates";

type Day = components["schemas"]["NeededDayOut"];
type Kind = components["schemas"]["KindNeedOut"];

const LEVEL: Record<Day["level"], { label: string; color: string }> = {
  short: { label: "חסרים אנשים", color: "red" },
  tight: { label: "צפוף", color: "orange" },
  ok: { label: "יש מספיק", color: "green" },
};

const ROLE: Record<Kind["job_role"], string> = { operator: "מפעילים", technician: "טכנאים" };

function kindName(kind: Kind): string {
  // `roleName` of position 1 is the lead's title: shift manager or technical lead.
  const role = kind.lead ? roleName(kind.job_role, 1) : ROLE[kind.job_role];
  return `${role} ${PLATFORM[kind.platform] ?? kind.platform}`;
}

function counts(need: { positions: number; free_people: number }): string {
  return `עמדות: ${need.positions}, פנויים: ${need.free_people}`;
}

/** How hard each day of the week is to staff. Numbers only: the server sends no names. */
export function NeededDays({ weekStart, queryKey }: { weekStart: string; queryKey: unknown[] }) {
  const query = useQuery({
    // Under the week's own key, so that changing a constraint refreshes the numbers too.
    queryKey: [...queryKey, "needed-days"],
    queryFn: () =>
      unwrap(
        api.GET("/me/weeks/{week_start}/needed-days", {
          params: { path: { week_start: weekStart } },
        }),
      ),
  });

  if (query.error) return <ErrorNote error={query.error} />;
  const days = query.data?.days ?? [];
  if (days.length === 0) return null;

  return (
    <Stack gap="xs">
      <Title order={3} size="h5">
        ימים שקשה לאייש
      </Title>
      <Text size="sm" c="dimmed">
        כדאי להשאיר פנויים את הימים שחסרים בהם אנשים, או לסמן אותם כמועדפים.
      </Text>
      {days.map((day) => (
        <Card key={day.day} withBorder p="sm">
          <Group justify="space-between" wrap="nowrap">
            <Text size="sm" fw={500}>
              {formatDayHeader(localDay(day.day))}
            </Text>
            <Badge color={LEVEL[day.level].color} variant="light">
              {LEVEL[day.level].label}
            </Badge>
          </Group>
          <Text size="sm">{counts(day)}</Text>
          {day.kinds
            .filter((kind) => kind.level !== "ok")
            .map((kind) => (
              <Text key={`${kind.job_role}-${kind.platform}-${kind.lead}`} size="xs" c="dimmed">
                {kindName(kind)}: {counts(kind)} ({LEVEL[kind.level].label})
              </Text>
            ))}
        </Card>
      ))}
    </Stack>
  );
}
