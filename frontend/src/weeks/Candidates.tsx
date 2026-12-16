/**
 * Staffing suggestions (an optional feature): everyone who fits a missing position.
 * First those who are free, then those who are not, each with why, so the coordinator can
 * ring them. Pressing any name assigns through the usual checks and confirmations.
 */
import { Badge, Button, Group, ScrollArea, Stack, Text } from "@mantine/core";

import type { components } from "../api/schema";

type Found = components["schemas"]["CandidatesOut"];
type Reason = components["schemas"]["BusyReasonOut"];

/** The reason in a few words, as the coordinator reads it next to the name. */
function reasonText(reason: Reason): string {
  switch (reason.kind) {
    case "constraint":
      return reason.text;
    case "absence":
      return `היעדרות: ${reason.text}`;
    case "overlap":
      return "בהתנגשות עם משמרת אחרת";
    case "short_rest":
      return "לא מספיק זמן מנוחה";
    case "over_contract":
      return "מעל כמות המשמרות בחוזה";
    default:
      return reason.kind;
  }
}

export function Candidates({
  found,
  search,
  onPick,
  pendingId,
}: {
  found: Found;
  search: string;
  onPick: (employeeId: number) => void;
  pendingId: number | undefined;
}) {
  const matches = (person: { first_name: string; last_name: string }) =>
    `${person.first_name} ${person.last_name}`.toLowerCase().includes(search.toLowerCase());
  const free = found.candidates.filter(matches);
  const others = found.others.filter(matches);

  return (
    <ScrollArea.Autosize mah={420}>
      <Stack gap="sm">
        <Stack gap={4} component="section" aria-label="יכולים לשבץ">
          <Text size="sm" fw={600}>
            יכולים לשבץ
          </Text>
          {free.length === 0 && (
            <Text size="sm" c="dimmed">
              אין עובד מתאים ופנוי
            </Text>
          )}
          {free.map((person) => (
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
                person.preferred_day ? <Badge size="xs">יום מועדף</Badge> : undefined
              }
            >
              {person.first_name} {person.last_name} · {person.shifts_assigned} מתוך{" "}
              {person.shifts_wanted} משמרות
            </Button>
          ))}
        </Stack>

        {others.length > 0 && (
          <Stack gap={4} component="section" aria-label="לא פנויים">
            <Text size="sm" fw={600}>
              לא פנויים — כדאי להתקשר
            </Text>
            {others.map((person) => (
              <Button
                key={person.employee_id}
                variant="subtle"
                color="gray"
                justify="space-between"
                fullWidth
                h="auto"
                py={6}
                loading={pendingId === person.employee_id}
                onClick={() => onPick(person.employee_id)}
              >
                <Group gap={6} wrap="wrap">
                  <Text size="sm" fw={500} c="var(--mantine-color-text)">
                    {person.first_name} {person.last_name}
                  </Text>
                  <Text size="sm" c="dimmed">
                    — {person.reasons.map(reasonText).join(" · ")}
                  </Text>
                </Group>
              </Button>
            ))}
          </Stack>
        )}
      </Stack>
    </ScrollArea.Autosize>
  );
}
