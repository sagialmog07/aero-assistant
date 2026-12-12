import {
  Button,
  Group,
  Loader,
  Modal,
  NumberInput,
  Select,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
} from "@mantine/core";
import { DateTimePicker } from "@mantine/dates";
import { useForm } from "@mantine/form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, isProblem, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { useToolChoices } from "../pages/shared/certifications";
import { ErrorNote } from "../layout/ErrorNote";
import { SEQUENCE } from "./shiftText";
import { changeTime, fillFromSite, type TimeField } from "./siteTimes";
import { allChosen, emptyRow, rowsOf, vehiclesBody, type VehicleRow } from "./shiftVehicles";
import { VehicleRows } from "./VehicleRows";

type ShiftOut = components["schemas"]["ShiftOut"];
type ShiftTypeOut = components["schemas"]["ShiftTypeOut"];

const SEQUENCES = Object.entries(SEQUENCE).map(([value, label]) => ({ value, label }));

interface FormValues {
  shift_type_id: string | null;
  tool_id: string | null;
  sequence_type: string;
  is_scramble: boolean;
  site_id: string | null;
  location: string;
  operators: number | string;
  technicians: number | string;
  report_at: Date | null;
  takeoff_at: Date | null;
  landing_at: Date | null;
  end_at: Date | null;
  vehicles: VehicleRow[];
  project_number: string;
  notes: string;
}

function initialValues(shift: ShiftOut | null): FormValues {
  if (!shift) {
    return {
      shift_type_id: null,
      tool_id: null,
      sequence_type: "air",
      is_scramble: false,
      site_id: null,
      location: "",
      operators: 1,
      technicians: 1,
      report_at: null,
      takeoff_at: null,
      landing_at: null,
      end_at: null,
      vehicles: [emptyRow()],
      project_number: "",
      notes: "",
    };
  }
  return {
    shift_type_id: shift.shift_type_id ? String(shift.shift_type_id) : null,
    tool_id: String(shift.tool_id),
    sequence_type: shift.sequence_type,
    is_scramble: shift.is_scramble,
    site_id: shift.site_id ? String(shift.site_id) : null,
    location: shift.location,
    operators: shift.positions.filter((p) => p.job_role === "operator").length,
    technicians: shift.positions.filter((p) => p.job_role === "technician").length,
    report_at: new Date(shift.report_at),
    takeoff_at: new Date(shift.takeoff_at),
    landing_at: new Date(shift.landing_at),
    end_at: new Date(shift.end_at),
    vehicles: rowsOf(shift.vehicles),
    project_number: shift.project_number ?? "",
    notes: shift.notes ?? "",
  };
}

interface Props {
  weekStart: string;
  shift: ShiftOut | null;
  onClose: () => void;
  /** A shift just became a scramble shift: the coordinator may ring who is free. */
  onScramble?: (shift: ShiftOut) => void;
}

export function ShiftFormModal({ open, ...props }: Props & { open: boolean }) {
  // A new form each time one opens: a form reads its starting values only once.
  return open ? <ShiftForm key={props.shift?.id ?? "new"} {...props} /> : null;
}

function ShiftForm({ weekStart, shift, onClose, onScramble }: Props) {
  const queryClient = useQueryClient();

  const shiftTypes = useQuery({
    queryKey: ["shift-types"],
    queryFn: () => unwrap(api.GET("/shift-types")),
  });

  const sites = useQuery({
    queryKey: ["sites", { retired: false }],
    queryFn: () => unwrap(api.GET("/sites", { params: { query: { retired: false } } })),
  });

  // The shift's own tool stays in the list even after it was retired.
  const tools = useToolChoices(shift ? [shift] : []);

  const form = useForm<FormValues>({
    initialValues: initialValues(shift),
  });
  // The times the manager typed, which the site never overwrites. A saved shift's takeoff
  // and landing count: they are what the client needs.
  const [typed, setTyped] = useState<ReadonlySet<TimeField>>(
    () => new Set<TimeField>(shift ? ["takeoff_at", "landing_at"] : []),
  );

  const vehiclesChanged = (rows: VehicleRow[]) =>
    JSON.stringify(rows) !== JSON.stringify(rowsOf(shift?.vehicles ?? []));

  const createMutation = useMutation({
    mutationFn: (values: FormValues) => {
      const times = {
        report_at: values.report_at!.toISOString(),
        takeoff_at: values.takeoff_at!.toISOString(),
        landing_at: values.landing_at!.toISOString(),
        end_at: values.end_at!.toISOString(),
      };
      if (values.shift_type_id) {
        return unwrap(
          api.POST("/shifts", {
            body: {
              shift_type_id: Number(values.shift_type_id),
              ...placeBody(values),
              ...detailsBody(values),
              ...times,
              vehicles: vehiclesBody(values.vehicles),
            },
          }),
        );
      }
      return unwrap(
        api.POST("/shifts", {
          body: {
            tool_id: Number(values.tool_id),
            operators: Number(values.operators),
            technicians: Number(values.technicians),
            ...placeBody(values),
            ...detailsBody(values),
            ...times,
            vehicles: vehiclesBody(values.vehicles),
          },
        }),
      );
    },
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      onClose();
      if (created.is_scramble) onScramble?.(created);
    },
  });

  const editMutation = useMutation({
    mutationFn: (values: FormValues) =>
      unwrap(
        api.PUT("/shifts/{shift_id}", {
          params: { path: { shift_id: shift!.id } },
          body: {
            version: shift!.version,
            tool_id: Number(values.tool_id),
            ...placeBody(values),
            ...detailsBody(values),
            // Left out when untouched, so an old shift with no chosen vehicle can still be edited.
            ...(vehiclesChanged(values.vehicles) ? { vehicles: vehiclesBody(values.vehicles) } : {}),
            operators: Number(values.operators),
            technicians: Number(values.technicians),
            report_at: values.report_at!.toISOString(),
            takeoff_at: values.takeoff_at!.toISOString(),
            landing_at: values.landing_at!.toISOString(),
            end_at: values.end_at!.toISOString(),
          },
        }),
      ),
    onSuccess: (changed) => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      onClose();
      const saved = changed.shifts[0];
      if (saved?.is_scramble && !shift?.is_scramble) onScramble?.(saved);
    },
  });

  const mutation = shift ? editMutation : createMutation;
  const error = mutation.error;

  function applyType(typeId: string | null) {
    form.setFieldValue("shift_type_id", typeId);
    if (typeId && shiftTypes.data) {
      const t = shiftTypes.data.find((st: ShiftTypeOut) => String(st.id) === typeId);
      if (t) {
        form.setFieldValue("tool_id", String(t.tool_id));
        form.setFieldValue("operators", t.operators_required);
        form.setFieldValue("technicians", t.technicians_required);
      }
    }
  }

  const noType = !form.values.shift_type_id;

  // The shift's own site stays in the list even after it was retired.
  const siteOptions = (sites.data ?? []).map((s) => ({ value: String(s.id), label: s.name }));
  if (shift?.site_id && sites.data && !sites.data.some((s) => s.id === shift.site_id)) {
    siteOptions.push({ value: String(shift.site_id), label: shift.location });
  }
  const siteOf = (id: string | null) => sites.data?.find((s) => String(s.id) === id);
  const site = siteOf(form.values.site_id);

  function chooseSite(id: string | null) {
    const chosen = siteOf(id);
    // The site last: the filled times carry the form as it was before this choice.
    form.setValues({
      ...(chosen ? fillFromSite(chosen, form.values, typed) : {}),
      site_id: id,
    });
  }

  function timeProps(field: TimeField) {
    return {
      ...form.getInputProps(field),
      // The picker answers with text such as "2027-01-12 11:00:00", in local time.
      onChange: (value: unknown) => {
        const time = value ? new Date(value as string) : null;
        form.setValues(changeTime(site, form.values, field, time, typed));
        setTyped((before) => {
          const after = new Set(before);
          if (time) after.add(field);
          else after.delete(field);
          return after;
        });
      },
    };
  }

  return (
    <Modal
      opened
      onClose={onClose}
      title={shift ? "עריכת משמרת" : "משמרת חדשה"}
      size="lg"
    >
      <form
        onSubmit={form.onSubmit((values) => {
          form.setValues(values);
          if ((!shift || vehiclesChanged(values.vehicles)) && !allChosen(values.vehicles)) {
            form.setFieldError("vehicles", "בחרו רכב לכל שורה, ולפחות רכב אחד");
            return;
          }
          mutation.mutate(values);
        })}
      >
        <Stack>
          {!shift && (
            <Select
              label="סוג משמרת (אופציונלי)"
              placeholder="בחרו סוג משמרת"
              data={
                shiftTypes.data?.map((t: ShiftTypeOut) => ({
                  value: String(t.id),
                  label: `${t.name} (${t.tool_name}, ${t.operators_required}+${t.technicians_required})`,
                })) ?? []
              }
              rightSection={shiftTypes.isLoading ? <Loader size="xs" /> : undefined}
              clearable
              value={form.values.shift_type_id}
              onChange={applyType}
            />
          )}

          <Group grow>
            <Select
              label="כלי"
              placeholder="בחרו כלי"
              data={tools.map((tool) => ({ value: String(tool.id), label: tool.name }))}
              required={noType}
              disabled={!noType && !shift}
              {...form.getInputProps("tool_id")}
            />
            <Select
              label="סוג רצף"
              data={SEQUENCES}
              allowDeselect={false}
              {...form.getInputProps("sequence_type")}
            />
          </Group>
          <Group grow>
            <NumberInput
              label="מפעילים"
              min={1}
              max={20}
              required={noType}
              disabled={!noType && !shift}
              {...form.getInputProps("operators")}
            />
            <NumberInput
              label="טכנאים"
              min={1}
              max={20}
              required={noType}
              disabled={!noType && !shift}
              {...form.getInputProps("technicians")}
            />
          </Group>

          <Select
            label="אתר"
            placeholder="בחרו אתר"
            description="כתבו המראה ונחיתה, והאתר יחשב מתי להגיע למשרד ומתי מסיימים"
            data={siteOptions}
            rightSection={sites.isLoading ? <Loader size="xs" /> : undefined}
            clearable
            value={form.values.site_id}
            onChange={chooseSite}
          />
          {!form.values.site_id && (
            <TextInput
              label="מיקום"
              placeholder="או כתבו מקום שאינו ברשימה"
              required
              maxLength={100}
              {...form.getInputProps("location")}
            />
          )}

          <Group grow>
            <DateTimePicker
              label="התייצבות"
              required
              valueFormat="DD/MM/YYYY HH:mm"
              {...timeProps("report_at")}
            />
            <DateTimePicker
              label="המראה"
              required
              valueFormat="DD/MM/YYYY HH:mm"
              {...timeProps("takeoff_at")}
            />
          </Group>
          <Group grow>
            <DateTimePicker
              label="נחיתה"
              required
              valueFormat="DD/MM/YYYY HH:mm"
              {...timeProps("landing_at")}
            />
            <DateTimePicker
              label="סיום"
              required
              valueFormat="DD/MM/YYYY HH:mm"
              {...timeProps("end_at")}
            />
          </Group>

          {site && (form.values.report_at || form.values.takeoff_at) && (
            <Button
              variant="subtle"
              size="compact-xs"
              style={{ alignSelf: "flex-start" }}
              onClick={() =>
                form.setValues(
                  fillFromSite(site, form.values, new Set(["takeoff_at", "landing_at"])),
                )
              }
            >
              חשב מחדש לפי האתר
            </Button>
          )}

          <VehicleRows
            rows={form.values.vehicles}
            onChange={(rows) => {
              form.setFieldValue("vehicles", rows);
              form.clearFieldError("vehicles");
            }}
            current={shift?.vehicles ?? []}
            error={form.errors.vehicles as string | undefined}
          />

          <Switch
            label="משמרת הזנקה"
            description="משמרת שלא תוכננה בשבועית. כל מי שמוסמך לכלי יקבל התראה מיד, גם מי שיש לו אילוץ"
            {...form.getInputProps("is_scramble", { type: "checkbox" })}
          />

          <TextInput
            label="מספר פרויקט"
            maxLength={20}
            {...form.getInputProps("project_number")}
          />
          <Textarea
            label="הערות למשמרת"
            description={`כל הצוות רואה אותן · ${form.values.notes.length}/300`}
            maxLength={300}
            autosize
            minRows={2}
            {...form.getInputProps("notes")}
          />

          <ErrorNote error={isProblem(error, "stale_data") ? null : error} />
          {isProblem(error, "stale_data") && (
            <Text size="sm" c="red">
              המשמרת שונתה בינתיים. סגרו ונסו שוב
            </Text>
          )}

          <Group justify="flex-end" mt="sm">
            <Button variant="default" onClick={onClose}>
              ביטול
            </Button>
            <Button type="submit" loading={mutation.isPending}>
              {shift ? "שמור" : "צור משמרת"}
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}

function detailsBody(values: FormValues) {
  return {
    sequence_type: values.sequence_type as "air" | "ground",
    is_scramble: values.is_scramble,
    project_number: values.project_number,
    notes: values.notes,
  };
}

/** A chosen site, or else the place as typed. */
function placeBody(values: FormValues) {
  return values.site_id ? { site_id: Number(values.site_id) } : { location: values.location };
}
