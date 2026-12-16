import {
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  Stack,
  Table,
  Tabs,
  Text,
  Title,
} from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router";

import { OrbiterPlaneIcon } from "../../brand/aircraft/icons";
import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";
import { SortieForm } from "./SortieForm";
import { VehiclesPage } from "./VehiclesPage";

type Flight = components["schemas"]["LogbookFlight"];

const FLIGHTS_PER_PAGE = 4;
const ORANGE_LINE = "2px solid var(--mantine-color-orange-6)";

function hours(minutes: number): string {
  return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;
}

function when(iso: string): string {
  return new Date(iso).toLocaleString("he-IL", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const ROWS: { label: string; value: (flight: Flight) => string }[] = [
  { label: "סוג מטע״ד ומס״ד", value: (f) => `${f.payload_type} ${f.payload_serial}` },
  { label: "אתר", value: (f) => f.site },
  { label: "מפעיל", value: (f) => f.operator_name ?? "" },
  { label: "טכנאי", value: (f) => f.technician_name ?? "" },
  { label: "שעת המראה", value: (f) => when(f.takeoff_at) },
  { label: "שעת נחיתה", value: (f) => when(f.landing_at) },
  { label: "מס״ד ישל״ט", value: (f) => f.gcs_serial },
  { label: "אנטנה (סוג ומס״ד)", value: (f) => `${f.antenna_type} ${f.antenna_serial}` },
];

function Soon() {
  return (
    <Text c="dimmed" mt="md">
      פיצ׳ר להמשך.
    </Text>
  );
}

/** The form for one flight, loaded in full (the book shows only some of its fields). */
function EditFlight({ sortieId, onClose }: { sortieId: number; onClose: () => void }) {
  const sortie = useQuery({
    queryKey: ["sortie", sortieId],
    queryFn: () =>
      unwrap(api.GET("/sorties/{sortie_id}", { params: { path: { sortie_id: sortieId } } })),
    staleTime: 0,
    gcTime: 0,
  });
  if (sortie.error) return <ErrorNote error={sortie.error} />;
  if (!sortie.data) return <Loader size="sm" />;
  return <SortieForm editing={sortie.data} onDone={onClose} onCancel={onClose} />;
}

/** A page of the logbook laid out like the paper one: four flights, one column each. */
function FlightsTab({ aircraftId }: { aircraftId: number }) {
  // Empty for the newest page, which the server picks.
  const [asked, setAsked] = useState<number | undefined>(undefined);
  // The flight being corrected, by its record number.
  const [editing, setEditing] = useState<number | null>(null);
  const book = useQuery({
    queryKey: ["logbook", aircraftId, asked ?? "newest"],
    queryFn: () =>
      unwrap(
        api.GET("/aircraft/{aircraft_id}/logbook", {
          params: { path: { aircraft_id: aircraftId }, query: asked ? { page: asked } : {} },
        }),
      ),
    placeholderData: (previous) => previous,
  });

  if (book.isLoading) return <Loader size="sm" mt="md" />;
  if (book.error || !book.data) return <ErrorNote error={book.error} />;
  const { page, pages, flights } = book.data;
  const managers = [...new Set(flights.map((f) => f.manager_name).filter(Boolean))].join(", ");

  return (
    <Stack mt="md">
      <Modal opened={editing !== null} onClose={() => setEditing(null)} title="עריכת טיסה" size="lg">
        {editing !== null && <EditFlight sortieId={editing} onClose={() => setEditing(null)} />}
      </Modal>
      <Table withTableBorder withColumnBorders aria-label="טיסות">
        <Table.Thead>
          <Table.Tr>
            <Table.Th />
            {Array.from({ length: FLIGHTS_PER_PAGE }, (_, index) => (
              <Table.Th key={index} ta="center" style={{ borderInlineStart: ORANGE_LINE }}>
                טיסה {(page - 1) * FLIGHTS_PER_PAGE + index + 1}
              </Table.Th>
            ))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {ROWS.map((row) => (
            <Table.Tr key={row.label}>
              <Table.Th scope="row" fw={500}>
                {row.label}
              </Table.Th>
              {Array.from({ length: FLIGHTS_PER_PAGE }, (_, index) => (
                <Table.Td key={index} ta="center" style={{ borderInlineStart: ORANGE_LINE }}>
                  {flights[index] ? row.value(flights[index]) : ""}
                </Table.Td>
              ))}
            </Table.Tr>
          ))}
          <Table.Tr>
            <Table.Th scope="row" fw={500}>
              עריכה
            </Table.Th>
            {Array.from({ length: FLIGHTS_PER_PAGE }, (_, index) => (
              <Table.Td key={index} ta="center" style={{ borderInlineStart: ORANGE_LINE }}>
                {flights[index] !== undefined && (
                  <Button
                    size="compact-sm"
                    variant="default"
                    aria-label={`ערוך טיסה ${(page - 1) * FLIGHTS_PER_PAGE + index + 1}`}
                    onClick={() => setEditing(flights[index]?.id ?? null)}
                  >
                    עריכה
                  </Button>
                )}
              </Table.Td>
            ))}
          </Table.Tr>
        </Table.Tbody>
      </Table>

      <Group justify="space-between">
        <Text>מנהל משמרת: {managers || "—"}</Text>
        <Stack gap={0} align="flex-end">
          <Text size="sm">שעות בעמוד זה: {hours(book.data.page_minutes)}</Text>
          <Text size="sm">שעות מצטברות: {hours(book.data.accumulated_minutes)}</Text>
        </Stack>
      </Group>

      <Group justify="space-between">
        <Group gap="xs">
          <Button variant="default" disabled={page <= 1} onClick={() => setAsked(1)}>
            עמוד ראשון
          </Button>
          <Button variant="default" disabled={page <= 1} onClick={() => setAsked(page - 1)}>
            עמוד קודם
          </Button>
        </Group>
        <Text>
          עמוד {page} מתוך {pages}
        </Text>
        <Group gap="xs">
          <Button variant="default" disabled={page >= pages} onClick={() => setAsked(page + 1)}>
            עמוד הבא
          </Button>
          <Button variant="default" disabled={page >= pages} onClick={() => setAsked(pages)}>
            עמוד אחרון
          </Button>
        </Group>
      </Group>
    </Stack>
  );
}

/** One aircraft's logbook (ספר מטוס). Only the flights tab exists so far. */
export function AircraftLogbookPage() {
  const { aircraftId } = useParams();
  const id = Number(aircraftId);
  const aircraft = useQuery({
    queryKey: ["aircraft", id],
    queryFn: () =>
      unwrap(api.GET("/aircraft/{aircraft_id}", { params: { path: { aircraft_id: id } } })),
    enabled: Number.isInteger(id),
  });

  return (
    <Stack maw={1000}>
      <ErrorNote error={aircraft.error} />
      {aircraft.isLoading && <Loader size="sm" />}
      {aircraft.data && (
        <>
          <Group gap="sm">
            <OrbiterPlaneIcon />
            <Title order={2}>
              ספר מטוס {aircraft.data.tool_name} -{" "}
              <span dir="ltr">{aircraft.data.tail_number}</span>
            </Title>
            {aircraft.data.retired && <Badge color="gray">יצא משימוש</Badge>}
          </Group>
          <Tabs defaultValue="flights" color="orange" keepMounted={false}>
            <Tabs.List>
              <Tabs.Tab value="history">היסטוריה</Tabs.Tab>
              <Tabs.Tab value="specs">מפרטים</Tabs.Tab>
              <Tabs.Tab value="flights">טיסות</Tabs.Tab>
              <Tabs.Tab value="components">כשירות רכיבים</Tabs.Tab>
            </Tabs.List>
            <Tabs.Panel value="history">
              <Soon />
            </Tabs.Panel>
            <Tabs.Panel value="specs">
              <Soon />
            </Tabs.Panel>
            <Tabs.Panel value="flights">
              <FlightsTab aircraftId={id} />
            </Tabs.Panel>
            <Tabs.Panel value="components" pt="md">
              <VehiclesPage embedded />
            </Tabs.Panel>
          </Tabs>
        </>
      )}
    </Stack>
  );
}
