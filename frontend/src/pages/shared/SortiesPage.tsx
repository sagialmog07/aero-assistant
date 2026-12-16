import {
  ActionIcon,
  Card,
  Group,
  Stack,
  Text,
  Title,
  Tooltip,
} from "@mantine/core";
import { IconEdit, IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { OrbiterTakeoffIcon } from "../../brand/aircraft/icons";
import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";
import { SortieForm } from "./SortieForm";

type SortieOut = components["schemas"]["SortieOut"];

function formatMinutes(minutes: number): string {
  return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleString("he-IL", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Sortie records (תיעודי גיחה): one flight of one aircraft in one shift. Any worker writes. */
export function SortiesPage() {
  const queryClient = useQueryClient();
  // The record being corrected, or null for a new one.
  const [editing, setEditing] = useState<SortieOut | null>(null);

  const recent = useQuery({
    queryKey: ["sorties"],
    queryFn: () => unwrap(api.GET("/sorties", { params: { query: { limit: 20 } } })),
  });

  const remove = useMutation({
    mutationFn: (sortie: SortieOut) =>
      unwrap(api.DELETE("/sorties/{sortie_id}", { params: { path: { sortie_id: sortie.id } } })),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sorties"] });
      queryClient.invalidateQueries({ queryKey: ["logbook"] });
    },
  });

  const items = recent.data?.items ?? [];

  return (
    <Stack maw={900}>
      <Group gap="xs">
        <OrbiterTakeoffIcon size={32} />
        <Title order={2}>תיעודי גיחה</Title>
      </Group>

      <SortieForm
        key={editing?.id ?? "new"}
        editing={editing}
        onDone={() => setEditing(null)}
        onCancel={() => setEditing(null)}
      />

      <Title order={3}>גיחות אחרונות</Title>
      <ErrorNote error={remove.error ?? recent.error} />
      {items.length === 0 && !recent.isLoading && (
        <Text size="sm" c="dimmed">
          עוד לא תועדו גיחות
        </Text>
      )}
      <Stack gap="xs">
        {items.map((sortie) => (
          <Card key={sortie.id} withBorder p="sm">
            <Group justify="space-between" wrap="nowrap" align="flex-start">
              <Stack gap={2}>
                <Group gap="xs">
                  <Text fw={600} size="sm" dir="ltr">
                    {sortie.tail_number}
                  </Text>
                  <Text size="sm">משמרת {sortie.shift_id}</Text>
                  <Text size="sm" c="dimmed">
                    <span dir="ltr">{formatTime(sortie.takeoff_at)} – {formatTime(sortie.landing_at)}</span> (
                    {formatMinutes(sortie.minutes)})
                  </Text>
                </Group>
                <Text size="xs" c="dimmed">
                  {[sortie.operator_name, sortie.technician_name].filter(Boolean).join(", ")}
                </Text>
              </Stack>
              <Group gap={4} wrap="nowrap">
                <Tooltip label="עריכה">
                  <ActionIcon
                    variant="subtle"
                    aria-label={`ערוך גיחה ${sortie.id}`}
                    onClick={() => setEditing(sortie)}
                  >
                    <IconEdit size={16} />
                  </ActionIcon>
                </Tooltip>
                <Tooltip label="מחיקה">
                  <ActionIcon
                    variant="subtle"
                    color="red"
                    aria-label={`מחק גיחה ${sortie.id}`}
                    loading={remove.isPending && remove.variables?.id === sortie.id}
                    onClick={() => {
                      if (window.confirm("למחוק את הגיחה?")) remove.mutate(sortie);
                    }}
                  >
                    <IconTrash size={16} />
                  </ActionIcon>
                </Tooltip>
              </Group>
            </Group>
          </Card>
        ))}
      </Stack>
    </Stack>
  );
}
