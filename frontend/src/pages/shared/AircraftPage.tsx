import { Badge, Card, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { IconPlane } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";

import { api, unwrap } from "../../api/client";
import { ErrorNote } from "../../layout/ErrorNote";

/** Activity: every aircraft in use, one card each. A card opens that aircraft's own page. */
export function AircraftPage() {
  const list = useQuery({
    queryKey: ["aircraft", { retired: false }],
    queryFn: () =>
      unwrap(api.GET("/aircraft", { params: { query: { retired: false } } })),
  });
  const items = list.data ?? [];

  return (
    <Stack maw={700}>
      <Group gap="xs">
        <IconPlane
          aria-hidden
          size={24}
          color="var(--mantine-color-orange-6)"
        />
        <Title order={2}>מטוסים</Title>
      </Group>
      <ErrorNote error={list.error} />
      {list.isLoading && <Loader size="sm" />}
      {!list.isLoading && items.length === 0 && (
        <Text size="sm" c="dimmed">
          אין מטוסים. מנהל מוסיף אותם בניהול מטוסים.
        </Text>
      )}
      <Stack gap="xs">
        {items.map((aircraft) => (
          <Card
            key={aircraft.id}
            withBorder
            p="sm"
            component={Link}
            to={`/aircraft/${aircraft.id}`}
            aria-label={`מטוס ${aircraft.tail_number}`}
          >
            <Group gap="sm">
              <Badge color={aircraft.tool_color} variant="light">
                {aircraft.tool_name}
              </Badge>
              <Text fw={600} size="sm" dir="ltr">
                {aircraft.tail_number}
              </Text>
            </Group>
          </Card>
        ))}
      </Stack>
    </Stack>
  );
}

/** One aircraft: the start of its logbook. Flights and hours come with the sortie records. */
export function AircraftDetailPage() {
  const { aircraftId } = useParams();
  const id = Number(aircraftId);
  const aircraft = useQuery({
    queryKey: ["aircraft", id],
    queryFn: () =>
      unwrap(
        api.GET("/aircraft/{aircraft_id}", {
          params: { path: { aircraft_id: id } },
        }),
      ),
    enabled: Number.isInteger(id),
  });

  return (
    <Stack maw={700}>
      <ErrorNote error={aircraft.error} />
      {aircraft.isLoading && <Loader size="sm" />}
      {aircraft.data && (
        <>
          <Group gap="sm">
            <IconPlane
              aria-hidden
              size={24}
              color="var(--mantine-color-orange-6)"
            />
            <Title order={2} dir="ltr">
              {aircraft.data.tail_number}
            </Title>
            <Badge color={aircraft.data.tool_color} variant="light">
              {aircraft.data.tool_name}
            </Badge>
            {aircraft.data.retired && <Badge color="gray">יצא משימוש</Badge>}
          </Group>
          <Text size="sm" c="dimmed">
            ספר המטוס יתמלא כאן: גיחות ושעות טיסה.
          </Text>
        </>
      )}
    </Stack>
  );
}
