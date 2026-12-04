/**
 * Staffing suggestions (an optional feature): who to talk to about a missing position.
 * When the feature is off on the server, the request does not exist and nothing is shown.
 */
import { Badge, Button, Group, ScrollArea, Stack, Text } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";

import { api, isProblem, unwrap } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";

export function Candidates({
  shiftId,
  slotId,
  onPick,
  pendingId,
}: {
  shiftId: number;
  slotId: number;
  onPick: (employeeId: number) => void;
  pendingId: number | undefined;
}) {
  const found = useQuery({
    queryKey: ["candidates", shiftId, slotId],
    queryFn: () =>
      unwrap(
        api.GET("/staffing-suggestions/shifts/{shift_id}/positions/{slot_id}", {
          params: { path: { shift_id: shiftId, slot_id: slotId } },
        }),
      ),
    retry: false,
  });

  if (isProblem(found.error, "not_found")) return null;
  if (found.error) return <ErrorNote error={found.error} />;
  if (!found.data) return null;

  return (
    <Stack gap={4} component="section" aria-label="עם מי כדאי לדבר">
      <Text size="sm" fw={600}>
        עם מי כדאי לדבר
      </Text>
      {found.data.candidates.length === 0 && (
        <Text size="sm" c="dimmed">
          אין עובד מתאים ופנוי
        </Text>
      )}
      <ScrollArea.Autosize mah={200}>
        <Stack gap={4}>
          {found.data.candidates.map((person) => (
            <Button
              key={person.employee_id}
              variant="light"
              justify="space-between"
              fullWidth
              h="auto"
              py={6}
              loading={pendingId === person.employee_id}
              onClick={() => onPick(person.employee_id)}
              rightSection={
                <Group gap={4}>
                  {person.preferred_day && <Badge size="xs">יום מועדף</Badge>}
                  {person.short_break && (
                    <Badge size="xs" color="yellow">
                      מנוחה קצרה
                    </Badge>
                  )}
                </Group>
              }
            >
              {person.first_name} {person.last_name} · {person.shifts_assigned} מתוך{" "}
              {person.shifts_wanted} משמרות
            </Button>
          ))}
        </Stack>
      </ScrollArea.Autosize>
      <Text size="sm" fw={600} mt="xs">
        כל העובדים
      </Text>
    </Stack>
  );
}
