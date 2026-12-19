import { Alert, Badge, Card, Group, Loader, SimpleGrid, Stack, Text, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";
import { SwapBadge } from "../../swaps/SwapBadge";
import { CancelBadge, CancelledName } from "../../weeks/Cancellation";
import { LodgingBadge } from "../../weeks/LodgingControls";
import { ScrambleBadge } from "../../weeks/ScrambleBadge";
import { ShiftExtras } from "../../weeks/ShiftExtras";
import { formatTime, roleName, textOn } from "../../weeks/shiftText";
import { formatDayHeader, localDay } from "../../weeks/weekDates";

type Shift = components["schemas"]["ShiftOut"];
type Office = components["schemas"]["TodayOfficeOut"];

const ROLE: Record<string, string> = { operator: "מטיס", technician: "טכנאי" };

/**
 * Today only, large: every shift with all its details and who is on it, then each office
 * post as a card of its own, built like a shift's.
 */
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
            {today.office.map((post) => (
              <OfficeToday key={post.duty_id} post={post} />
            ))}
          </SimpleGrid>
        </>
      )}
    </Stack>
  );
}

const OFFICE_COLOR = "#fdba74";

/** A card's colored top line: the hours, large, and what it is. */
function CardHeader({ color, hours, title }: { color: string; hours: ReactNode; title: string }) {
  return (
    <Group justify="space-between" px="md" py="xs" style={{ background: color, color: textOn(color) }}>
      <Text fw={700} size="xl" dir="ltr">
        {hours}
      </Text>
      <Text fw={700}>{title}</Text>
    </Group>
  );
}

/** One row of a card: the place on the left in gray, the person large on the right. */
function PlaceRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Group justify="space-between" wrap="nowrap" gap="xs">
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      {children}
    </Group>
  );
}

function Missing() {
  return (
    <Badge color="red" variant="light" size="lg">
      חסר
    </Badge>
  );
}

/** A shift with everything the weekly plan shows about it, the names large. */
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
      <CardHeader
        color={color}
        hours={`${formatTime(shift.report_at)}–${formatTime(shift.end_at)}`}
        title={shift.tool_name}
      />
      <Stack gap={6} p="md">
        <Group gap="xs">
          <Text fw={600}>{shift.location}</Text>
          <ScrambleBadge shift={shift} />
          <CancelBadge shift={shift} />
          <Text size="xs" c="dimmed">
            מס״ד {shift.id}
          </Text>
        </Group>
        <Text size="sm">
          הגעה למשרד <span dir="ltr">{formatTime(shift.report_at)}</span> · המראה{" "}
          <span dir="ltr">{formatTime(shift.takeoff_at)}</span> · נחיתה{" "}
          <span dir="ltr">{formatTime(shift.landing_at)}</span> · סיום{" "}
          <span dir="ltr">{formatTime(shift.end_at)}</span>
        </Text>
        {shift.positions.map((position) => (
          <PlaceRow key={position.slot_id} label={roleName(position.job_role, position.position)}>
            {cancelled ? (
              <CancelledName shift={shift} position={position} />
            ) : position.person ? (
              <Text size="lg" fw={600} ta="end">
                {position.person.first_name} {position.person.last_name}{" "}
                <LodgingBadge position={position} /> <SwapBadge position={position} />
              </Text>
            ) : position.missing ? (
              <Missing />
            ) : (
              <Text c="dimmed">—</Text>
            )}
          </PlaceRow>
        ))}
        <ShiftExtras shift={shift} />
      </Stack>
    </Card>
  );
}

/** An office post, as a card like a shift's: its hours on top and one row a place. */
function OfficeToday({ post }: { post: Office }) {
  const places = Math.max(post.headcount, post.people.length);
  const role = ROLE[post.job_role] ?? post.job_role;
  return (
    <Card
      withBorder
      radius="md"
      p={0}
      aria-label={`עובדי משרד ${formatTime(post.start_at)}–${formatTime(post.end_at)}`}
      style={{ borderColor: OFFICE_COLOR, borderWidth: 2 }}
    >
      <CardHeader
        color={OFFICE_COLOR}
        hours={`${formatTime(post.start_at)}–${formatTime(post.end_at)}`}
        title="עובדי משרד"
      />
      <Stack gap={6} p="md">
        <Group gap="xs">
          <Text fw={600}>{role}</Text>
          {post.project_number && (
            <Text size="sm" c="dimmed">
              פרויקט {post.project_number}
            </Text>
          )}
        </Group>
        {Array.from({ length: places }, (_, index) => (
          <PlaceRow key={index} label={`${role} ${index + 1}`}>
            {post.people[index] ? (
              <Text size="lg" fw={600}>
                {post.people[index]}
              </Text>
            ) : (
              <Missing />
            )}
          </PlaceRow>
        ))}
      </Stack>
    </Card>
  );
}
