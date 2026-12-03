import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  Stack,
  Tabs,
  Text,
  TextInput,
  Textarea,
  Title,
  Tooltip,
} from "@mantine/core";
import { DateTimePicker } from "@mantine/dates";
import { useForm } from "@mantine/form";
import { IconEdit, IconPlus, IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { isManager, useMe } from "../auth/session";
import { type CalendarEntry, MonthView } from "../calendar/MonthView";
import { ErrorNote } from "../layout/ErrorNote";
import { NO_SENSITIVE_DETAILS } from "../weeks/privacyNote";

type EventOut = components["schemas"]["EventOut"];

const STATUS_LABEL: Record<string, string> = {
  pending: "ממתין",
  approved: "מאושר",
  rejected: "נדחה",
};
const STATUS_COLOR: Record<string, string> = {
  pending: "yellow",
  approved: "green",
  rejected: "red",
};

function formatDT(iso: string) {
  return new Date(iso).toLocaleString("he-IL", {
    timeZone: "Asia/Jerusalem",
    day: "numeric",
    month: "long",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function AbsenceFormModal({
  opened,
  onClose,
}: {
  opened: boolean;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const form = useForm({
    initialValues: {
      start_at: null as Date | null,
      end_at: null as Date | null,
      reason: "",
      details: "",
    },
  });

  const mutation = useMutation({
    mutationFn: (values: typeof form.values) =>
      unwrap(
        api.POST("/absences", {
          body: {
            start_at: values.start_at!.toISOString(),
            end_at: values.end_at!.toISOString(),
            reason: values.reason,
            details: values.details || null,
            employee_id: null,
          },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["upcoming"] });
      queryClient.invalidateQueries({ queryKey: ["calendar"] });
      onClose();
      form.reset();
    },
  });

  return (
    <Modal opened={opened} onClose={onClose} title="בקשת היעדרות">
      <form onSubmit={form.onSubmit((v) => mutation.mutate(v))}>
        <Stack>
          <DateTimePicker
            label="התחלה *"
            required
            valueFormat="DD/MM/YYYY HH:mm"
            value={form.values.start_at}
            onChange={(v) => form.setFieldValue("start_at", v ? new Date(v) : null)}
          />
          <DateTimePicker
            label="סיום *"
            required
            valueFormat="DD/MM/YYYY HH:mm"
            value={form.values.end_at}
            onChange={(v) => form.setFieldValue("end_at", v ? new Date(v) : null)}
          />
          <TextInput
            label="סיבה *"
            required
            maxLength={100}
            description={NO_SENSITIVE_DETAILS}
            {...form.getInputProps("reason")}
          />
          <Textarea
            label="פרטים"
            maxLength={500}
            rows={3}
            {...form.getInputProps("details")}
          />
          <ErrorNote error={mutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>ביטול</Button>
            <Button type="submit" loading={mutation.isPending}>שלח בקשה</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}

function EventFormModal({
  opened,
  onClose,
  event,
}: {
  opened: boolean;
  onClose: () => void;
  event?: EventOut;
}) {
  const queryClient = useQueryClient();
  const isEdit = event !== undefined;

  const form = useForm({
    initialValues: {
      title: event?.title ?? "",
      description: event?.description ?? "",
      start_at: event ? new Date(event.start_at) : null as Date | null,
      end_at: event ? new Date(event.end_at) : null as Date | null,
    },
  });

  const mutation = useMutation({
    mutationFn: (values: typeof form.values) => {
      const body = {
        title: values.title,
        description: values.description || null,
        start_at: values.start_at!.toISOString(),
        end_at: values.end_at!.toISOString(),
      };
      if (isEdit) {
        return unwrap(
          api.PUT("/calendar/events/{event_id}", {
            params: { path: { event_id: event.id } },
            body: { ...body, version: event.version },
          }),
        );
      }
      return unwrap(api.POST("/calendar/events", { body }));
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["upcoming"] });
      queryClient.invalidateQueries({ queryKey: ["calendar"] });
      onClose();
      form.reset();
    },
  });

  return (
    <Modal opened={opened} onClose={onClose} title={isEdit ? "עריכת אירוע" : "אירוע חדש"}>
      <form onSubmit={form.onSubmit((v) => mutation.mutate(v))}>
        <Stack>
          <TextInput label="כותרת *" required maxLength={100} {...form.getInputProps("title")} />
          <DateTimePicker
            label="התחלה *"
            required
            valueFormat="DD/MM/YYYY HH:mm"
            value={form.values.start_at}
            onChange={(v) => form.setFieldValue("start_at", v ? new Date(v) : null)}
          />
          <DateTimePicker
            label="סיום *"
            required
            valueFormat="DD/MM/YYYY HH:mm"
            value={form.values.end_at}
            onChange={(v) => form.setFieldValue("end_at", v ? new Date(v) : null)}
          />
          <Textarea
            label="תיאור"
            maxLength={1000}
            rows={3}
            {...form.getInputProps("description")}
          />
          <ErrorNote error={mutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>ביטול</Button>
            <Button type="submit" loading={mutation.isPending}>{isEdit ? "שמור" : "הוסף"}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}

function EntryCard({
  entry,
  manager,
  onEdit,
  onDelete,
}: {
  entry: CalendarEntry;
  manager: boolean;
  onEdit: (event: EventOut) => void;
  onDelete: (event: EventOut) => void;
}) {
  return (
    <Card withBorder p="sm">
      <Group justify="space-between" wrap="nowrap">
        <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
          <Group gap="xs">
            <Badge size="xs" color={entry.kind === "event" ? "blue" : "orange"} variant="light">
              {entry.kind === "event" ? "אירוע" : "היעדרות"}
            </Badge>
            <Text size="sm" fw={600}>
              {entry.kind === "event" ? entry.title : entry.employee_name}
            </Text>
            {entry.kind === "absence" && (
              <Badge size="xs" color={STATUS_COLOR[entry.status]} variant="light">
                {STATUS_LABEL[entry.status]}
              </Badge>
            )}
          </Group>
          <Text size="xs" c="dimmed">
            {formatDT(entry.start_at)} – {formatDT(entry.end_at)}
          </Text>
          {entry.kind === "event" && entry.description && (
            <Text size="xs" c="dimmed">{entry.description}</Text>
          )}
          {entry.kind === "absence" && entry.reason && (
            <Text size="xs" c="dimmed">{entry.reason}</Text>
          )}
        </Stack>
        {manager && entry.kind === "event" && (
          <Group gap={4} wrap="nowrap">
            <Tooltip label="ערוך">
              <ActionIcon
                size="sm"
                variant="subtle"
                aria-label="ערוך אירוע"
                onClick={() => onEdit(entry)}
              >
                <IconEdit size={15} />
              </ActionIcon>
            </Tooltip>
            <Tooltip label="מחק">
              <ActionIcon
                size="sm"
                variant="subtle"
                color="red"
                aria-label="מחק אירוע"
                onClick={() => onDelete(entry)}
              >
                <IconTrash size={15} />
              </ActionIcon>
            </Tooltip>
          </Group>
        )}
      </Group>
    </Card>
  );
}

export function CalendarPage() {
  const { data: me } = useMe();
  const manager = me ? isManager(me) : false;
  const queryClient = useQueryClient();

  const upcomingQuery = useQuery({
    queryKey: ["upcoming"],
    queryFn: () =>
      unwrap(api.GET("/calendar/upcoming", { params: { query: { limit: 20 } } })),
    enabled: !!me,
  });

  const pendingQuery = useQuery({
    queryKey: ["absences-pending"],
    queryFn: () =>
      unwrap(api.GET("/absences/pending", { params: { query: { limit: 50, after_id: undefined } } })),
    enabled: !!me && manager,
  });

  const [absenceOpen, setAbsenceOpen] = useState(false);
  const [addEventOpen, setAddEventOpen] = useState(false);
  const [editEvent, setEditEvent] = useState<EventOut | null>(null);
  const [deleteEvent, setDeleteEvent] = useState<EventOut | null>(null);

  const deleteEventMutation = useMutation({
    mutationFn: (e: EventOut) =>
      unwrap(
        api.DELETE("/calendar/events/{event_id}", {
          params: { path: { event_id: e.id }, query: { version: e.version } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["upcoming"] });
      queryClient.invalidateQueries({ queryKey: ["calendar"] });
      setDeleteEvent(null);
    },
  });

  const approveAbsence = useMutation({
    mutationFn: ({ id, version }: { id: number; version: number }) =>
      unwrap(
        api.POST("/absences/{absence_id}/approve", {
          params: { path: { absence_id: id }, query: { version } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["absences-pending"] });
      queryClient.invalidateQueries({ queryKey: ["upcoming"] });
      queryClient.invalidateQueries({ queryKey: ["calendar"] });
    },
  });

  const rejectAbsence = useMutation({
    mutationFn: ({ id, version }: { id: number; version: number }) =>
      unwrap(
        api.POST("/absences/{absence_id}/reject", {
          params: { path: { absence_id: id }, query: { version } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["absences-pending"] });
      queryClient.invalidateQueries({ queryKey: ["upcoming"] });
      queryClient.invalidateQueries({ queryKey: ["calendar"] });
    },
  });

  const entries = upcomingQuery.data?.entries ?? [];
  const pending = pendingQuery.data?.absences ?? [];

  const renderEntry = (entry: CalendarEntry) => (
    <EntryCard
      entry={entry}
      manager={manager}
      onEdit={setEditEvent}
      onDelete={setDeleteEvent}
    />
  );

  return (
    <Stack maw={800}>
      <Group justify="space-between">
        <Title order={2}>לוח שנה</Title>
        <Group gap="xs">
          <Button size="sm" variant="default" onClick={() => setAbsenceOpen(true)}>
            בקשת היעדרות
          </Button>
          {manager && (
            <Button
              size="sm"
              leftSection={<IconPlus size={16} />}
              onClick={() => setAddEventOpen(true)}
            >
              אירוע חדש
            </Button>
          )}
        </Group>
      </Group>

      <ErrorNote error={upcomingQuery.error} />
      {upcomingQuery.isLoading && <Loader size="sm" />}

      <Tabs defaultValue="upcoming" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="upcoming">הקרוב</Tabs.Tab>
          <Tabs.Tab value="month">חודש</Tabs.Tab>
          {manager && (
            <Tabs.Tab value="pending">
              היעדרויות ממתינות
              {pending.length > 0 && (
                <Badge size="xs" ms="xs">{pending.length}</Badge>
              )}
            </Tabs.Tab>
          )}
        </Tabs.List>

        <Tabs.Panel value="month" pt="md">
          <MonthView renderEntry={renderEntry} />
        </Tabs.Panel>

        <Tabs.Panel value="upcoming" pt="md">
          {entries.length === 0 && !upcomingQuery.isLoading && (
            <Text size="sm" c="dimmed">אין אירועים קרובים</Text>
          )}
          <Stack gap="sm">
            {entries.map((entry) => (
              <div key={`${entry.kind}-${entry.id}`}>{renderEntry(entry)}</div>
            ))}
          </Stack>
        </Tabs.Panel>

        {manager && (
          <Tabs.Panel value="pending" pt="md">
            {pending.length === 0 && (
              <Text size="sm" c="dimmed">אין בקשות ממתינות</Text>
            )}
            <Stack gap="sm">
              {pending.map((a) => (
                <Card key={a.id} withBorder p="sm">
                  <Group justify="space-between" wrap="nowrap">
                    <Stack gap={2} style={{ flex: 1 }}>
                      <Text size="sm" fw={600}>{a.employee_name}</Text>
                      <Text size="xs" c="dimmed">
                        {formatDT(a.start_at)} – {formatDT(a.end_at)}
                      </Text>
                      <Text size="xs" c="dimmed">{a.reason}</Text>
                    </Stack>
                    <Group gap={4} wrap="nowrap">
                      <Button
                        size="compact-xs"
                        color="green"
                        loading={approveAbsence.isPending}
                        onClick={() => approveAbsence.mutate({ id: a.id, version: a.version })}
                      >
                        אשר
                      </Button>
                      <Button
                        size="compact-xs"
                        color="red"
                        variant="subtle"
                        loading={rejectAbsence.isPending}
                        onClick={() => rejectAbsence.mutate({ id: a.id, version: a.version })}
                      >
                        דחה
                      </Button>
                    </Group>
                  </Group>
                </Card>
              ))}
            </Stack>
          </Tabs.Panel>
        )}
      </Tabs>

      <AbsenceFormModal opened={absenceOpen} onClose={() => setAbsenceOpen(false)} />
      <EventFormModal
        opened={addEventOpen || editEvent !== null}
        onClose={() => { setAddEventOpen(false); setEditEvent(null); }}
        event={editEvent ?? undefined}
      />

      <Modal
        opened={deleteEvent !== null}
        onClose={() => setDeleteEvent(null)}
        title="מחיקת אירוע"
      >
        <Stack>
          <Text size="sm">האם למחוק את האירוע?</Text>
          <ErrorNote error={deleteEventMutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeleteEvent(null)}>ביטול</Button>
            <Button
              color="red"
              loading={deleteEventMutation.isPending}
              onClick={() => deleteEvent && deleteEventMutation.mutate(deleteEvent)}
            >
              מחק
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
