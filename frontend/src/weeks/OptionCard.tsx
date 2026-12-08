import { Badge, Box, Button, Card, Group, Stack, Text } from "@mantine/core";
import type { ReactNode } from "react";

import type { components } from "../api/schema";
import { explanationText } from "./explanationText";
import { describe } from "./priorityText";
import { roleName } from "./shiftText";
import { missingBy, optionShifts } from "./optionShifts";

type ShiftOut = components["schemas"]["ShiftOut"];
type OptionOut = components["schemas"]["OptionOut"];
type Placement = OptionOut["placements"][number];
type Priority = components["schemas"]["PriorityOut"];

/** One possible roster: how it compares, and whom it would place. */
export function OptionCard({
  number,
  option,
  shifts,
  priorities,
  isShared,
  applying,
  disabled,
  onApply,
  save,
}: {
  number: number;
  option: OptionOut;
  shifts: ShiftOut[];
  priorities: Priority[];
  isShared: (placement: Placement) => boolean;
  applying: boolean;
  disabled: boolean;
  onApply: () => void;
  /** Keeping this option as a draft. */
  save?: ReactNode;
}) {
  const drivers = option.missing_drivers.reduce((sum, w) => sum + w.c1 + w.regular, 0);
  const unmet = priorities.filter((p) => option.unmet_priority_ids.includes(p.id));
  const below = option.below_contract.map(
    (b) => `${b.person.first_name} ${b.person.last_name} (${b.held}/${b.contract})`,
  );

  return (
    <Card role="article" aria-label={`אפשרות ${number}`} p="sm">
      <Stack gap="xs">
        <Group justify="space-between">
          <Text fw={700}>אפשרות {number}</Text>
          {option.timed_out && <Badge color="orange">לא הוכח שזה המקסימום</Badge>}
        </Group>

        {/* At the top: the list below is long. */}
        <Button
          loading={applying}
          disabled={disabled || option.placements.length === 0}
          onClick={onApply}
          aria-label={`החל את אפשרות ${number}`}
        >
          החל את האפשרות הזו
        </Button>
        {save}

        <Text size="sm">{explanationText(option.explanation)}</Text>

        <Box>
          <Line label="עמדות ששובצו" value={option.placements.length} />
          <Line label="עמדות חסרות" value={option.missing.length} bad={option.missing.length > 0} />
          <Line label="מתחת לחוזה" value={below.length} bad={below.length > 0} />
          {below.length > 0 && (
            <Text size="xs" c="dimmed">
              {below.join(", ")}
            </Text>
          )}
          {option.priorities_total > 0 && (
            <Line
              label="עדיפויות שמתקיימות"
              value={`${option.priorities_met}/${option.priorities_total}`}
              bad={option.priorities_met < option.priorities_total}
            />
          )}
          {unmet.map((priority) => (
            <Text key={priority.id} size="xs" c="dimmed">
              לא מתקיימת: {describe(priority)}
            </Text>
          ))}
          <Line label="נהגים חסרים" value={drivers} bad={drivers > 0} />
          <Line label="ימים מועדפים שהתקבלו" value={option.preferred_days_met} />
        </Box>

        <Box>
          {optionShifts(option, shifts).map(({ id, label, placements }) => (
            <Box key={id} mt="xs">
              <Text size="xs" fw={700}>
                {label}
              </Text>
              {placements.map((p) => (
                <Text
                  key={p.slot_id}
                  size="xs"
                  px={4}
                  bg={isShared(p) ? undefined : "yellow.2"}
                  c={isShared(p) ? undefined : "black"}
                  data-differs={!isShared(p) || undefined}
                >
                  {roleName(p.job_role, p.position)}: {p.person.first_name} {p.person.last_name}
                </Text>
              ))}
              {missingBy(option.missing, id).map((m) => (
                <Text key={m.slot_id} size="xs" px={4} c="red">
                  {roleName(m.job_role, m.position)}: חסר
                </Text>
              ))}
            </Box>
          ))}
        </Box>
      </Stack>
    </Card>
  );
}

function Line({ label, value, bad }: { label: string; value: number | string; bad?: boolean }) {
  return (
    <Group justify="space-between" wrap="nowrap">
      <Text size="sm">{label}</Text>
      <Text size="sm" fw={700} c={bad ? "red" : undefined}>
        {value}
      </Text>
    </Group>
  );
}
