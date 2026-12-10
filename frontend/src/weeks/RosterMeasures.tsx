import { Group, Text } from "@mantine/core";

import type { components } from "../api/schema";
import { describe } from "./priorityText";

export function Line({ label, value, bad }: { label: string; value: number | string; bad?: boolean }) {
  return (
    <Group justify="space-between" wrap="nowrap">
      <Text size="sm">{label}</Text>
      <Text size="sm" fw={700} c={bad ? "red" : undefined}>
        {value}
      </Text>
    </Group>
  );
}

interface Props {
  /** Who is under their contract, already written out. */
  below: string[];
  prioritiesMet: number;
  prioritiesTotal: number;
  unmet: components["schemas"]["PriorityOut"][];
  missingDrivers: number;
  preferredDaysMet: number;
}

/** How a possible roster does, as both an option and a saved draft show it. */
export function RosterMeasures(props: Props) {
  return (
    <>
      <Line label="מתחת לחוזה" value={props.below.length} bad={props.below.length > 0} />
      {props.below.length > 0 && (
        <Text size="xs" c="dimmed">
          {props.below.join(", ")}
        </Text>
      )}
      {props.prioritiesTotal > 0 && (
        <Line
          label="עדיפויות שמתקיימות"
          value={`${props.prioritiesMet}/${props.prioritiesTotal}`}
          bad={props.prioritiesMet < props.prioritiesTotal}
        />
      )}
      {props.unmet.map((priority) => (
        <Text key={priority.id} size="xs" c="dimmed">
          לא מתקיימת: {describe(priority)}
        </Text>
      ))}
      <Line label="נהגים חסרים" value={props.missingDrivers} bad={props.missingDrivers > 0} />
      <Line label="ימים מועדפים שהתקבלו" value={props.preferredDaysMet} />
    </>
  );
}
