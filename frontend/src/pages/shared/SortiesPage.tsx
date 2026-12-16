import {
  ActionIcon,
  Card,
  Collapse,
  Group,
  SimpleGrid,
  Stack,
  Text,
  Title,
  Tooltip,
  UnstyledButton,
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

/** All of a record's details, small, for an opened card in the list. */
function SortieDetails({ sortie }: { sortie: SortieOut }) {
  const rows: [string, React.ReactNode][] = [
    ["משמרת (מס״ד)", sortie.shift_id],
    ["מספר זנב", <span dir="ltr">{sortie.tail_number}</span>],
    ["מנהל משמרת", sortie.manager_name ?? "—"],
    ["מטיס", sortie.operator_name ?? "—"],
    ["טכנאי", sortie.technician_name ?? "—"],
    ["מי המריא", sortie.takeoff_by_name ?? "—"],
    ["מי הנחית", sortie.landing_by_name ?? "—"],
    [
      "המראה – נחיתה",
      <span dir="ltr">
        {formatTime(sortie.takeoff_at)} – {formatTime(sortie.landing_at)}
      </span>,
    ],
    ["זמן טיסה", formatMinutes(sortie.minutes)],
    ["מטע״ד", `${sortie.payload_type} ${sortie.payload_serial}`],
    ["מס״ד ישל״ט", sortie.gcs_serial],
    ["אנטנה", `${sortie.antenna_type} ${sortie.antenna_serial}`],
  ];
  return (
    <SimpleGrid
      cols={{ base: 1, xs: 2 }}
      spacing="xs"
      verticalSpacing={2}
      mt="xs"
      pt="xs"
      style={{ borderTop: "1px solid var(--mantine-color-default-border)" }}
    >
      {rows.map(([label, value]) => (
        <Text key={label} size="xs">
          <Text span size="xs" c="dimmed">
            {label}:
          </Text>{" "}
          {value}
        </Text>
      ))}
    </SimpleGrid>
  );
}

/** Sortie records (תיעודי גיחה): one flight of one aircraft in one shift. Any worker writes. */
export function SortiesPage() {
  const queryClient = useQueryClient();
  // The record being corrected, or null for a new one.
  const [editing, setEditing] = useState<SortieOut | null>(null);
  // The cards opened to show all their details; several may be open.
  const [opened, setOpened] = useState<ReadonlySet<number>>(new Set());
  const toggle = (id: number) =>
    setOpened((now) => {
      const next = new Set(now);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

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
              <UnstyledButton
                onClick={() => toggle(sortie.id)}
                aria-expanded={opened.has(sortie.id)}
                aria-controls={`sortie-${sortie.id}`}
                style={{ flex: 1 }}
              >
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
              </UnstyledButton>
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
            <Collapse expanded={opened.has(sortie.id)} keepMounted={false} id={`sortie-${sortie.id}`}>
              <SortieDetails sortie={sortie} />
            </Collapse>
          </Card>
        ))}
      </Stack>
    </Stack>
  );
}
