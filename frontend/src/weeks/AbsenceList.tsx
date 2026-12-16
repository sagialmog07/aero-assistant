import { Card, Stack, Text } from "@mantine/core";

import type { components } from "../api/schema";
import { formatMoment } from "./entryText";

/** The approved absences of a week; nothing when there are none. */
export function AbsenceList({ absences }: { absences: components["schemas"]["WeekAbsenceOut"][] }) {
  if (absences.length === 0) return null;
  return (
    <Stack gap="xs">
      <Text fw={600}>היעדרויות מאושרות</Text>
      {absences.map((a) => (
        <Card key={a.id} withBorder p="sm">
          <Text size="sm">
            <span dir="ltr">{formatMoment(a.start_at)} – {formatMoment(a.end_at)}</span>
          </Text>
          <Text size="xs" c="dimmed">
            {a.reason}
          </Text>
        </Card>
      ))}
    </Stack>
  );
}
