import { Anchor, Group, Loader, Stack, Text, Title, UnstyledButton } from "@mantine/core";
import {
  IconCircle,
  IconDiamond,
  IconHexagon,
  IconPentagon,
  IconPlane,
  IconSquare,
  IconTriangle,
  type Icon,
} from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";

type AircraftOut = components["schemas"]["AircraftOut"];

// One shape for each type, in the order the types appear, then around again.
const SHAPES: Icon[] = [IconTriangle, IconCircle, IconSquare, IconDiamond, IconPentagon, IconHexagon];

/** The aircraft in use, grouped by type: a heading, then a shape for each aircraft with its tail number. */
export function AircraftPage() {
  const list = useQuery({
    queryKey: ["aircraft", { retired: false }],
    queryFn: () => unwrap(api.GET("/aircraft", { params: { query: { retired: false } } })),
  });

  // The server sends them by type, then tail number.
  const groups: { toolId: number; name: string; color: string; aircraft: AircraftOut[] }[] = [];
  for (const aircraft of list.data ?? []) {
    const last = groups[groups.length - 1];
    if (last && last.toolId === aircraft.tool_id) last.aircraft.push(aircraft);
    else
      groups.push({
        toolId: aircraft.tool_id,
        name: aircraft.tool_name,
        color: aircraft.tool_color,
        aircraft: [aircraft],
      });
  }

  return (
    <Stack maw={800} gap="lg">
      <Group gap="xs">
        <IconPlane aria-hidden size={24} color="var(--mantine-color-orange-6)" />
        <Title order={2}>מטוסים</Title>
      </Group>
      <ErrorNote error={list.error} />
      {list.isLoading && <Loader size="sm" />}
      {!list.isLoading && groups.length === 0 && (
        <Text size="sm" c="dimmed">
          אין מטוסים. מנהל מוסיף אותם בניהול מטוסים.
        </Text>
      )}
      {groups.map((group, index) => {
        const Shape = SHAPES[index % SHAPES.length] ?? IconCircle;
        return (
          <Stack key={group.toolId} gap="xs" component="section" aria-label={`מטוסים מסוג ${group.name}`}>
            <Title order={3} ta="center" style={{ borderBottom: "2px solid currentColor" }}>
              {group.name}
            </Title>
            <Group justify="center" gap="xl" align="flex-start">
              {group.aircraft.map((aircraft) => (
                <UnstyledButton
                  key={aircraft.id}
                  component={Link}
                  to={`/aircraft/${aircraft.id}`}
                  aria-label={`מטוס ${aircraft.tail_number}`}
                >
                  <Stack gap={2} align="center">
                    <Shape size={48} color={group.color} aria-hidden />
                    <Text fw={600} size="sm" dir="ltr">
                      {aircraft.tail_number}
                    </Text>
                  </Stack>
                </UnstyledButton>
              ))}
            </Group>
          </Stack>
        );
      })}
      <Anchor component={Link} to="/sorties" size="sm">
        תיעוד גיחה חדשה
      </Anchor>
    </Stack>
  );
}
