import { Alert, Badge, Card, Group, Loader, SimpleGrid, Stack, Text, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";
import { formatTime, roleName, textOn } from "../../weeks/shiftText";
import { formatDayHeader, localDay } from "../../weeks/weekDates";

type Shift = components["schemas"]["ShiftOut"];
type Office = components["schemas"]["TodayOfficeOut"];

const ROLE: Record<string, string> = { operator: "מטיס", technician: "טכנאי" };

/** Today only, large: every shift with who is on it, and who is in the office and when. */
export function TodayBoard() {
  const query = useQuery({
    queryKey: ["today"],
    queryFn: () => unwrap(api.GET("/today")),
  });
  const today = query.data;

  return (
    <Stack gap="sm" component="section" aria-label="היום">
      <Title order={3}>היום{today && ` — ${formatDayHeader(localDay(today.day))}`}</Title>
      <ErrorNote error={query.error} />
      {query.isLoading && <Loader size="sm" />}
      {today && !today.published && (
        <Alert variant="light" color="gray">
          השבועית עוד לא פורסמה
        </Alert>
      )}
      {today?.published !== false && today && (
        <>
          {today.shifts.length === 0 && (
            <Text c="dimmed">אין משמרות היום</Text>
          )}
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="md">
            {today.shifts.map((shift) => (
              <ShiftToday key={shift.id} shift={shift} />
            ))}
          </SimpleGrid>
          {today.office.length > 0 && <OfficeToday posts={today.office} />}
        </>
      )}
    </Stack>
  );
}

function ShiftToday({ shift }: { shift: Shift }) {
  const color = shift.tool_color ?? "#c2410c";
  const cancelled = shift.cancellation != null;
  return (
    <Card
      withBorder
      radius="md"
      p={0}
      aria-label={`משמרת ${shift.tool_name} ${shift.location}`}
      style={{ borderColor: color, borderWidth: 2, opacity: cancelled ? 0.6 : 1 }}
    >
      <Group justify="space-between" px="md" py="xs" style={{ background: color, color: textOn(color) }}>
        <Text fw={700} size="xl" dir="ltr">
          {formatTime(shift.report_at)}–{formatTime(shift.end_at)}
        </Text>
        <Text fw={700}>{shift.tool_name}</Text>
      </Group>
      <Stack gap={6} p="md">
        <Group gap="xs">
          <Text fw={600}>{shift.location}</Text>
          {cancelled && (
            <Badge color="red" variant="light">
              בוטלה
            </Badge>
          )}
          {shift.is_scramble && (
            <Badge color="orange" variant="filled">
              הזנקה
            </Badge>
          )}
        </Group>
        {!cancelled &&
          shift.positions.map((position) => (
            <Group key={position.slot_id} justify="space-between" wrap="nowrap" gap="xs">
              <Text size="sm" c="dimmed">
                {roleName(position.job_role, position.position)}
              </Text>
              {position.person ? (
                <Text size="lg" fw={600}>
                  {position.person.first_name} {position.person.last_name}
                </Text>
              ) : (
                <Badge color="red" variant="light" size="lg">
                  חסר
                </Badge>
              )}
            </Group>
          ))}
      </Stack>
    </Card>
  );
}

function OfficeToday({ posts }: { posts: Office[] }) {
  return (
    <Card
      withBorder
      radius="md"
      p="md"
      aria-label="עובדי משרד היום"
      style={{ borderColor: "var(--mantine-color-orange-3)", borderWidth: 2 }}
    >
      <Title order={4} mb="xs">
        עובדי משרד
      </Title>
      <Stack gap="sm">
        {posts.map((post) => (
          <Group key={post.duty_id} justify="space-between" wrap="wrap" gap="xs">
            <Stack gap={0}>
              <Text fw={700} size="lg" dir="ltr" ta="start">
                {formatTime(post.start_at)}–{formatTime(post.end_at)}
              </Text>
              <Text size="sm" c="dimmed">
                {ROLE[post.job_role] ?? post.job_role}
                {post.project_number ? ` · פרויקט ${post.project_number}` : ""}
              </Text>
            </Stack>
            <Text size="lg" fw={600}>
              {post.people.length > 0 ? post.people.join(", ") : "—"}{" "}
              <Text span size="sm" c="dimmed">
                ({post.people.length}/{post.headcount})
              </Text>
            </Text>
          </Group>
        ))}
      </Stack>
    </Card>
  );
}
