import { ActionIcon, Badge, Group } from "@mantine/core";

import type { components } from "../api/schema";
import { dayName } from "./entryText";

type PreferenceOut = components["schemas"]["PreferenceOut"];

interface Props {
  preferences: PreferenceOut[];
  canRemove: (preference: PreferenceOut) => boolean;
  onRemove: (preference: PreferenceOut) => void;
}

/** The preferred days of a week, each with a remove mark where this viewer may. */
export function PreferenceBadges({ preferences, canRemove, onRemove }: Props) {
  return (
    <Group gap="xs">
      {preferences.map((p) => (
        <Badge
          key={p.id}
          variant="light"
          size="lg"
          rightSection={
            canRemove(p) ? (
              <ActionIcon
                size="xs"
                variant="transparent"
                color="gray"
                aria-label="מחק העדפה"
                onClick={() => onRemove(p)}
              >
                ×
              </ActionIcon>
            ) : undefined
          }
        >
          {dayName(p.day)}
          {p.note ? ` — ${p.note}` : ""}
        </Badge>
      ))}
    </Group>
  );
}
