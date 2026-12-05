import { Alert, Badge, Button, Group, Stack, Text } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";

import type { components } from "../api/schema";
import { shiftName } from "./optionShifts";
import { roleName } from "./shiftText";

type NewRunOut = components["schemas"]["NewRunOut"];
type ShiftOut = components["schemas"]["ShiftOut"];

/** What was saved after applying an option. */
export function RunResult({
  result,
  shifts,
  onClose,
}: {
  result: NewRunOut;
  shifts: ShiftOut[];
  onClose: () => void;
}) {
  return (
    <Stack>
      <Group>
        <Badge color="green" size="lg">
          שובצו {result.filled_count} עמדות
        </Badge>
        {result.timed_out && (
          <Badge color="orange" size="lg">
            הופסק בזמן
          </Badge>
        )}
      </Group>

      {result.not_submitted.length > 0 && (
        <Alert color="yellow" title="לא שלחו שבועם" icon={<IconAlertTriangle size={16} />}>
          {result.not_submitted.map((p) => `${p.first_name} ${p.last_name}`).join(", ")}
        </Alert>
      )}

      {result.missing.length > 0 ? (
        <div>
          <Text size="sm" fw={600} c="red" mb="xs">
            עמדות חסרות ({result.missing.length})
          </Text>
          <Stack gap="xs">
            {result.missing.map((m) => (
              <div key={m.slot_id}>
                <Text size="sm">
                  {shiftName(shifts, m.shift_id)} — {roleName(m.job_role, m.position)}
                  {m.reason === "time_limit" && (
                    <Badge color="gray" size="xs" ms="xs">
                      לא הגיע לעמדה זו
                    </Badge>
                  )}
                </Text>
                {m.options.length > 0 && (
                  <Text size="xs" c="dimmed">
                    אפשר לפנות אל: {m.options.map((p) => `${p.first_name} ${p.last_name}`).join(", ")}
                  </Text>
                )}
              </div>
            ))}
          </Stack>
        </div>
      ) : (
        <Alert color="green">כל העמדות שובצו בהצלחה</Alert>
      )}

      <Button onClick={onClose} mt="sm">
        סגור
      </Button>
    </Stack>
  );
}
