import {
  ActionIcon,
  Button,
  Group,
  Loader,
  Modal,
  NumberInput,
  Select,
  Stack,
  Text,
  TextInput,
} from "@mantine/core";
import { DateTimePicker } from "@mantine/dates";
import { useForm } from "@mantine/form";
import { IconPlus, IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, isProblem, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { changeTime, fillFromSite, type TimeField } from "./siteTimes";

type ShiftOut = components["schemas"]["ShiftOut"];
type ShiftTypeOut = components["schemas"]["ShiftTypeOut"];

const PLATFORMS: { value: string; label: string }[] = [
  { value: "2c", label: "2C" },
  { value: "3b", label: "3B" },
];

const LICENSES: { value: string; label: string }[] = [
  { value: "regular", label: "רגיל" },
  { value: "c1", label: "C1" },
];

interface VehicleRow {
  license_required: string;
}

interface FormValues {
  shift_type_id: string | null;
  platform: string | null;
  site_id: string | null;
  location: string;
  operators: number | string;
  technicians: number | string;
  report_at: Date | null;
  takeoff_at: Date | null;
  landing_at: Date | null;
  end_at: Date | null;
  vehicles: VehicleRow[];
}

function initialValues(shift: ShiftOut | null): FormValues {
  if (!shift) {
    return {
      shift_type_id: null,
      platform: null,
      site_id: null,
      location: "",
      operators: 1,
      technicians: 1,
      report_at: null,
      takeoff_at: null,
      landing_at: null,
      end_at: null,
      vehicles: [{ license_required: "regular" }, { license_required: "c1" }],
    };
  }
  return {
    shift_type_id: shift.shift_type_id ? String(shift.shift_type_id) : null,
    platform: shift.platform,
    site_id: shift.site_id ? String(shift.site_id) : null,
    location: shift.location,
    operators: shift.positions.filter((p) => p.job_role === "operator").length,
    technicians: shift.positions.filter((p) => p.job_role === "technician").length,
    report_at: new Date(shift.report_at),
    takeoff_at: new Date(shift.takeoff_at),
    landing_at: new Date(shift.landing_at),
    end_at: new Date(shift.end_at),
    vehicles: shift.vehicles.map((v) => ({ license_required: v.license_required })),
  };
}

interface Props {
  weekStart: string;
  shift: ShiftOut | null;
  onClose: () => void;
}

export function ShiftFormModal({ open, ...props }: Props & { open: boolean }) {
  // A new form each time one opens: a form reads its starting values only once.
  return open ? <ShiftForm key={props.shift?.id ?? "new"} {...props} /> : null;
}

function ShiftForm({ weekStart, shift, onClose }: Props) {
  const queryClient = useQueryClient();

  const shiftTypes = useQuery({
    queryKey: ["shift-types"],
    queryFn: () => unwrap(api.GET("/shift-types")),
  });

  const sites = useQuery({
    queryKey: ["sites", { retired: false }],
    queryFn: () => unwrap(api.GET("/sites", { params: { query: { retired: false } } })),
  });

  const form = useForm<FormValues>({
    initialValues: initialValues(shift),
  });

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
              ...times,
              vehicles: vehiclesBody(values.vehicles),
            },
          }),
        );
      }
      return unwrap(
        api.POST("/shifts", {
          body: {
            platform: values.platform as "2c" | "3b",
            operators: Number(values.operators),
            technicians: Number(values.technicians),
            ...placeBody(values),
            ...times,
            vehicles: vehiclesBody(values.vehicles),
          },
        }),
      );
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      onClose();
    },
  });

  const editMutation = useMutation({
    mutationFn: (values: FormValues) =>
      unwrap(
        api.PUT("/shifts/{shift_id}", {
          params: { path: { shift_id: shift!.id } },
          body: {
            version: shift!.version,
            platform: values.platform as "2c" | "3b",
            ...placeBody(values),
            operators: Number(values.operators),
            technicians: Number(values.technicians),
            report_at: values.report_at!.toISOString(),
            takeoff_at: values.takeoff_at!.toISOString(),
            landing_at: values.landing_at!.toISOString(),
            end_at: values.end_at!.toISOString(),
          },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      onClose();
    },
  });

  const mutation = shift ? editMutation : createMutation;
  const error = mutation.error;

  function applyType(typeId: string | null) {
    form.setFieldValue("shift_type_id", typeId);
    if (typeId && shiftTypes.data) {
      const t = shiftTypes.data.find((st: ShiftTypeOut) => String(st.id) === typeId);
      if (t) {
        form.setFieldValue("platform", t.platform);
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
    form.setValues({ ...(chosen ? fillFromSite(chosen, form.values) : {}), site_id: id });
  }

  function timeProps(field: TimeField) {
    return {
      ...form.getInputProps(field),
      // The picker answers with text such as "2027-01-12 11:00:00", in local time.
      onChange: (value: unknown) =>
        form.setValues(
          changeTime(site, form.values, field, value ? new Date(value as string) : null),
        ),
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
                  label: `${t.name} (${t.platform.toUpperCase()}, ${t.operators_required}+${t.technicians_required})`,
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
              label="פלטפורמה"
              placeholder="בחרו פלטפורמה"
              data={PLATFORMS}
              required={noType}
              disabled={!noType && !shift}
              {...form.getInputProps("platform")}
            />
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
            description="האתר ממלא את שעות ההמראה, הנחיתה והסיום לפי שעת ההתייצבות"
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

          {site && form.values.report_at && (
            <Button
              variant="subtle"
              size="compact-xs"
              style={{ alignSelf: "flex-start" }}
              onClick={() => form.setValues(fillFromSite(site, form.values))}
            >
              חשב מחדש לפי האתר
            </Button>
          )}

          {!shift && (
            <>
              <Text size="sm" fw={500}>רכבים</Text>
              <Stack gap="xs">
                {form.values.vehicles.map((v, i) => (
                  <Group key={i}>
                    <Select
                      flex={1}
                      placeholder="סוג רישיון"
                      data={LICENSES}
                      value={v.license_required}
                      onChange={(val) =>
                        form.setFieldValue(
                          "vehicles",
                          form.values.vehicles.map((r, j) =>
                            j === i ? { license_required: val ?? "regular" } : r,
                          ),
                        )
                      }
                    />
                    <ActionIcon
                      color="red"
                      variant="light"
                      onClick={() =>
                        form.setFieldValue(
                          "vehicles",
                          form.values.vehicles.filter((_, j) => j !== i),
                        )
                      }
                    >
                      <IconTrash size={16} />
                    </ActionIcon>
                  </Group>
                ))}
                {form.values.vehicles.length < 10 && (
                  <Button
                    variant="light"
                    leftSection={<IconPlus size={14} />}
                    size="xs"
                    onClick={() =>
                      form.setFieldValue("vehicles", [
                        ...form.values.vehicles,
                        { license_required: "regular" },
                      ])
                    }
                  >
                    הוסף רכב
                  </Button>
                )}
              </Stack>
            </>
          )}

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

/** A chosen site, or else the place as typed. */
function placeBody(values: FormValues) {
  return values.site_id ? { site_id: Number(values.site_id) } : { location: values.location };
}

function vehiclesBody(vehicles: VehicleRow[]) {
  return vehicles.map((v) => ({ license_required: v.license_required as "regular" | "c1" }));
}

