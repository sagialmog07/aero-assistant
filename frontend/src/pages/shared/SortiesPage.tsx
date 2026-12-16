import {
  ActionIcon,
  Button,
  Card,
  Group,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import { DateTimePicker } from "@mantine/dates";
import { useForm } from "@mantine/form";
import { IconEdit, IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { OrbiterTakeoffIcon } from "../../brand/aircraft/icons";
import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";

type SortieOut = components["schemas"]["SortieOut"];
type CrewMember = components["schemas"]["CrewMember"];

interface Values {
  shift_id: number | string;
  manager_id: string | null;
  operator_id: string | null;
  technician_id: string | null;
  aircraft_id: string | null;
  payload_type: string;
  payload_serial: string;
  takeoff_at: Date | null;
  takeoff_by_id: string | null;
  landing_at: Date | null;
  landing_by_id: string | null;
  gcs_serial: string;
  antenna_type: "MR" | "LR";
  antenna_serial: string;
}

const EMPTY: Values = {
  shift_id: "",
  manager_id: null,
  operator_id: null,
  technician_id: null,
  aircraft_id: null,
  payload_type: "",
  payload_serial: "",
  takeoff_at: null,
  takeoff_by_id: null,
  landing_at: null,
  landing_by_id: null,
  gcs_serial: "",
  antenna_type: "MR",
  antenna_serial: "",
};

const id = (value: number | null) => (value === null ? null : String(value));
const num = (value: string | null) => (value === null ? null : Number(value));

function fromRecord(sortie: SortieOut): Values {
  return {
    shift_id: sortie.shift_id,
    manager_id: id(sortie.manager_id),
    operator_id: id(sortie.operator_id),
    technician_id: id(sortie.technician_id),
    aircraft_id: String(sortie.aircraft_id),
    payload_type: sortie.payload_type,
    payload_serial: sortie.payload_serial,
    takeoff_at: new Date(sortie.takeoff_at),
    takeoff_by_id: id(sortie.takeoff_by_id),
    landing_at: new Date(sortie.landing_at),
    landing_by_id: id(sortie.landing_by_id),
    gcs_serial: sortie.gcs_serial,
    antenna_type: sortie.antenna_type === "LR" ? "LR" : "MR",
    antenna_serial: sortie.antenna_serial,
  };
}

function options(people: CrewMember[], keep: (person: CrewMember) => boolean) {
  return people.filter(keep).map((p) => ({ value: String(p.id), label: p.name }));
}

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

  const people = useQuery({
    queryKey: ["sortie-people"],
    queryFn: () => unwrap(api.GET("/sorties/people")),
  });
  const aircraft = useQuery({
    queryKey: ["aircraft", { retired: false }],
    queryFn: () => unwrap(api.GET("/aircraft", { params: { query: { retired: false } } })),
  });
  const defaults = useQuery({
    queryKey: ["sortie-defaults"],
    queryFn: () => unwrap(api.GET("/sorties/defaults", { params: { query: {} } })),
    staleTime: 0,
    gcTime: 0,
  });
  const recent = useQuery({
    queryKey: ["sorties"],
    queryFn: () => unwrap(api.GET("/sorties", { params: { query: { limit: 20 } } })),
  });

  const form = useForm<Values>({ initialValues: EMPTY });

  // The form starts with the shift now, its manager, and the person in their own role.
  const started = useRef(false);
  useEffect(() => {
    if (!defaults.data || started.current) return;
    started.current = true;
    const d = defaults.data;
    form.setValues({
      shift_id: d.shift_id ?? "",
      manager_id: id(d.manager_id),
      operator_id: id(d.operator_id),
      technician_id: id(d.technician_id),
      takeoff_by_id: id(d.operator_id),
      landing_by_id: id(d.operator_id),
    });
  }, [defaults.data, form]);

  const save = useMutation({
    mutationFn: (values: Values) => {
      const body = {
        shift_id: Number(values.shift_id),
        aircraft_id: Number(values.aircraft_id),
        manager_id: num(values.manager_id),
        operator_id: num(values.operator_id),
        technician_id: num(values.technician_id),
        takeoff_by_id: num(values.takeoff_by_id),
        landing_by_id: num(values.landing_by_id),
        payload_type: values.payload_type,
        payload_serial: values.payload_serial,
        takeoff_at: new Date(values.takeoff_at ?? "").toISOString(),
        landing_at: new Date(values.landing_at ?? "").toISOString(),
        gcs_serial: values.gcs_serial,
        antenna_type: values.antenna_type,
        antenna_serial: values.antenna_serial,
      };
      return editing
        ? unwrap(
            api.PUT("/sorties/{sortie_id}", {
              params: { path: { sortie_id: editing.id } },
              body: { ...body, version: editing.version },
            }),
          )
        : unwrap(api.POST("/sorties", { body }));
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sorties"] });
      // A new flight keeps the shift and the people, which are usually the same next time.
      form.setValues({
        ...EMPTY,
        shift_id: form.values.shift_id,
        manager_id: form.values.manager_id,
        operator_id: form.values.operator_id,
        technician_id: form.values.technician_id,
        takeoff_by_id: form.values.takeoff_by_id,
        landing_by_id: form.values.landing_by_id,
        aircraft_id: form.values.aircraft_id,
        payload_type: form.values.payload_type,
        payload_serial: form.values.payload_serial,
        gcs_serial: form.values.gcs_serial,
        antenna_type: form.values.antenna_type,
        antenna_serial: form.values.antenna_serial,
      });
      setEditing(null);
    },
  });

  const remove = useMutation({
    mutationFn: (sortie: SortieOut) =>
      unwrap(api.DELETE("/sorties/{sortie_id}", { params: { path: { sortie_id: sortie.id } } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["sorties"] }),
  });

  // Another shift number brings that shift's manager.
  async function chooseShift(value: number | string) {
    form.setFieldValue("shift_id", value);
    if (typeof value !== "number" || value < 1) return;
    const found = await unwrap(
      api.GET("/sorties/defaults", { params: { query: { shift_id: value } } }),
    );
    form.setFieldValue("manager_id", id(found.manager_id));
  }

  function startEditing(sortie: SortieOut) {
    setEditing(sortie);
    form.setValues(fromRecord(sortie));
  }

  const crew = people.data ?? [];
  const items = recent.data?.items ?? [];

  return (
    <Stack maw={900}>
      <Group gap="xs">
        <OrbiterTakeoffIcon size={32} />
        <Title order={2}>תיעודי גיחה</Title>
      </Group>

      <form
        onSubmit={form.onSubmit((values) => {
          if (!values.aircraft_id || !values.takeoff_at || !values.landing_at) return;
          save.mutate(values);
        })}
      >
        <Card withBorder>
          <Stack>
            {editing && <Text fw={600}>עריכת גיחה</Text>}
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <NumberInput
                label="משמרת (מס״ד)"
                required
                min={1}
                allowDecimal={false}
                value={form.values.shift_id}
                onChange={chooseShift}
              />
              <Select
                label="מנהל משמרת"
                clearable
                searchable
                data={options(crew, (p) => p.is_shift_manager)}
                {...form.getInputProps("manager_id")}
              />
              <Select
                label="מטיס"
                clearable
                searchable
                data={options(crew, (p) => p.is_operator)}
                {...form.getInputProps("operator_id")}
              />
              <Select
                label="טכנאי"
                clearable
                searchable
                data={options(crew, (p) => p.is_technician)}
                {...form.getInputProps("technician_id")}
              />
              <Select
                label="מספר זנב"
                required
                searchable
                data={(aircraft.data ?? []).map((a) => ({
                  value: String(a.id),
                  label: `${a.tail_number} (${a.tool_name})${a.serviceable ? "" : " — לא שמיש"}`,
                }))}
                {...form.getInputProps("aircraft_id")}
              />
              {(aircraft.data ?? []).some(
                (a) => String(a.id) === form.values.aircraft_id && !a.serviceable,
              ) && (
                <Text size="sm" c="red" role="alert">
                  המטוס מסומן כלא שמיש. אפשר לתעד, אבל כדאי לבדוק שבחרתם נכון.
                </Text>
              )}
              <TextInput
                label="סוג מטע״ד"
                required
                maxLength={40}
                {...form.getInputProps("payload_type")}
              />
              <TextInput
                label="מס״ד מטע״ד"
                required
                maxLength={40}
                {...form.getInputProps("payload_serial")}
              />
              <TextInput
                label="מס״ד ישל״ט"
                required
                maxLength={40}
                {...form.getInputProps("gcs_serial")}
              />
              <DateTimePicker
                label="שעת המראה"
                required
                valueFormat="DD/MM/YYYY HH:mm"
                {...form.getInputProps("takeoff_at")}
              />
              <Select
                label="מי המריא"
                clearable
                searchable
                data={options(crew, (p) => p.is_operator)}
                {...form.getInputProps("takeoff_by_id")}
              />
              <DateTimePicker
                label="שעת נחיתה"
                required
                valueFormat="DD/MM/YYYY HH:mm"
                {...form.getInputProps("landing_at")}
              />
              <Select
                label="מי הנחית"
                clearable
                searchable
                data={options(crew, (p) => p.is_operator)}
                {...form.getInputProps("landing_by_id")}
              />
              <Stack gap={4}>
                <Text size="sm" fw={500}>
                  סוג אנטנה
                </Text>
                <SegmentedControl
                  data={["MR", "LR"]}
                  dir="ltr"
                  {...form.getInputProps("antenna_type")}
                />
              </Stack>
              <TextInput
                label="מס״ד אנטנה"
                required
                maxLength={40}
                {...form.getInputProps("antenna_serial")}
              />
            </SimpleGrid>
            <ErrorNote error={save.error} />
            <Group justify="flex-end">
              {editing && (
                <Button
                  variant="default"
                  onClick={() => {
                    setEditing(null);
                    form.reset();
                  }}
                >
                  ביטול
                </Button>
              )}
              <Button type="submit" loading={save.isPending}>
                {editing ? "שמור שינויים" : "שמור גיחה"}
              </Button>
            </Group>
          </Stack>
        </Card>
      </form>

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
                    onClick={() => startEditing(sortie)}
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
