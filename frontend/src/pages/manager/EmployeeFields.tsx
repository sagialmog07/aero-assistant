import { Checkbox, Group, NumberInput, Select } from "@mantine/core";
import type { UseFormReturnType } from "@mantine/form";

import { CertificationBoxes } from "./CertificationBoxes";
import type { useToolChoices, Certification } from "../shared/certifications";
import { MANAGER_SHIFTS_NOTE } from "../shared/managerShifts";

const LICENSE_OPTS = [
  { value: "none", label: "ללא" },
  { value: "regular", label: "רגיל" },
  { value: "c1", label: "C1" },
];

const ROLE_OPTS = [
  { value: "employee", label: "עובד" },
  { value: "manager", label: "מנהל" },
];

export interface EmployeeValues {
  is_operator: boolean;
  is_technician: boolean;
  is_shift_manager: boolean;
  is_technical_lead: boolean;
  certifications: Certification[];
  driver_license: "none" | "regular" | "c1";
  shifts_per_week: number;
  permission_role: "employee" | "manager";
}

/** What a manager sets about an employee, when approving a sign-up and when editing. */
export function EmployeeFields<T extends EmployeeValues>({
  form: whole,
  tools,
}: {
  form: UseFormReturnType<T>;
  tools: ReturnType<typeof useToolChoices>;
}) {
  // Only the fields above are read or written, whatever else the form holds.
  const form = whole as unknown as UseFormReturnType<EmployeeValues>;
  return (
    <>
      <Group>
        <Checkbox label="מפעיל" {...form.getInputProps("is_operator", { type: "checkbox" })} />
        <Checkbox label="טכנאי" {...form.getInputProps("is_technician", { type: "checkbox" })} />
      </Group>

      {form.values.is_operator && (
        <Group gap="xs">
          <CertificationBoxes
            role="operator"
            tools={tools}
            value={form.values.certifications}
            onChange={(rows) => form.setFieldValue("certifications", rows)}
          />
          <Checkbox
            label="מנהל משמרת"
            {...form.getInputProps("is_shift_manager", { type: "checkbox" })}
          />
        </Group>
      )}

      {form.values.is_technician && (
        <Group gap="xs">
          <CertificationBoxes
            role="technician"
            tools={tools}
            value={form.values.certifications}
            onChange={(rows) => form.setFieldValue("certifications", rows)}
          />
          <Checkbox
            label="מוביל טכני"
            {...form.getInputProps("is_technical_lead", { type: "checkbox" })}
          />
        </Group>
      )}

      <Group grow>
        <Select label="רישיון נהיגה" data={LICENSE_OPTS} {...form.getInputProps("driver_license")} />
        <NumberInput
          label="משמרות בשבוע"
          description={form.values.permission_role === "manager" ? MANAGER_SHIFTS_NOTE : undefined}
          min={0}
          max={7}
          {...form.getInputProps("shifts_per_week")}
        />
        <Select label="תפקיד מערכת" data={ROLE_OPTS} {...form.getInputProps("permission_role")} />
      </Group>
    </>
  );
}
