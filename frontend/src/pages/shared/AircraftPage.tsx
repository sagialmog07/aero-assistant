import { Anchor, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { api, unwrap } from "../../api/client";
import { OrbiterPlaneIcon } from "../../brand/aircraft/icons";
import { ErrorNote } from "../../layout/ErrorNote";
import { AircraftGroups } from "./AircraftGroups";

/** The aircraft in use, grouped by type: a title per type, then each aircraft's drawing. */
export function AircraftPage() {
  const list = useQuery({
    queryKey: ["aircraft", { retired: false }],
    queryFn: () => unwrap(api.GET("/aircraft", { params: { query: { retired: false } } })),
  });
  const aircraft = list.data ?? [];

  return (
    <Stack maw={800} gap="lg">
      <Group gap="xs">
        <OrbiterPlaneIcon aria-hidden />
        <Title order={2}>מטוסים</Title>
      </Group>
      <ErrorNote error={list.error} />
      {list.isLoading && <Loader size="sm" />}
      {!list.isLoading && aircraft.length === 0 && (
        <Text size="sm" c="dimmed">
          אין מטוסים. מנהל מוסיף אותם בניהול מטוסים.
        </Text>
      )}
      <AircraftGroups aircraft={aircraft} />
      <Anchor component={Link} viewTransition to="/sorties" size="sm">
        תיעוד גיחה חדשה
      </Anchor>
    </Stack>
  );
}
