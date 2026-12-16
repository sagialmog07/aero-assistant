import {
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
} from "@mantine/core";
import { DateTimePicker } from "@mantine/dates";
import { useForm } from "@mantine/form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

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

/**
 * The sortie record form: a new flight, or the correction of one (`editing`).
 * Any worker may use it. The logbook (ספר מטוס) opens it for a flight's correction.
 */
export function SortieForm({
  editing,
  onDone,
  onCancel,
}: {
  editing: SortieOut | null;
  onDone: () => void;
  onCancel: () => void;
}) {
  const queryClient = useQueryClient();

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
    enabled: !editing,
  });
  const form = useForm<Values>({ initialValues: editing ? fromRecord(editing) : EMPTY });

  // The form starts with the shift now, its manager, and the person in their own role.
  const started = useRef(false);
  useEffect(() => {
    if (editing || !defaults.data || started.current) return;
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
  }, [defaults.data, editing, form]);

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
      // A flight shows in its aircraft's logbook, so every logbook page is read again.
      queryClient.invalidateQueries({ queryKey: ["logbook"] });
      if (editing) {
        onDone();
        return;
      }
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
    },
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

  const crew = people.data ?? [];

  return (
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
                <Button variant="default" onClick={onCancel}>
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
  );
}
