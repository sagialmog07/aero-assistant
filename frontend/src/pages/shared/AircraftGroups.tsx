import { Group, Stack, Text, Title, UnstyledButton } from "@mantine/core";
import type { ReactNode } from "react";
import { Link } from "react-router";

import type { components } from "../../api/schema";
import { AircraftIcon } from "../../brand/aircraft/icons";
import { markTransition } from "../../brand/transition";

type AircraftOut = components["schemas"]["AircraftOut"];

const OUTLINE = "var(--mantine-color-text)";
const FAULT = "var(--mantine-color-red-7)";
const FINE = "var(--mantine-color-green-8)";

/**
 * The aircraft grouped by type: a title "מטוסי 2C", then each aircraft as its drawing with
 * the tail number and its state under it. Pressing one opens its logbook. A drawing is
 * outlined dark gray, or red when the aircraft is not serviceable.
 */
export function AircraftGroups({
  aircraft,
  actions,
}: {
  aircraft: AircraftOut[];
  /** Buttons under an aircraft, outside the link (for managers). */
  actions?: (aircraft: AircraftOut) => ReactNode;
}) {
  // The server sends them by type, then tail number.
  const groups: { toolId: number; name: string; aircraft: AircraftOut[] }[] = [];
  for (const one of aircraft) {
    const last = groups[groups.length - 1];
    if (last && last.toolId === one.tool_id) last.aircraft.push(one);
    else groups.push({ toolId: one.tool_id, name: one.tool_name, aircraft: [one] });
  }

  return (
    <Stack gap="xl">
      {groups.map((group) => (
        <Stack key={group.toolId} gap="sm" component="section" aria-label={`מטוסי ${group.name}`}>
          <Title order={3} ta="center" style={{ borderBottom: "2px solid currentColor" }}>
            מטוסי {group.name}
          </Title>
          <Group justify="center" gap="xl" align="flex-start">
            {group.aircraft.map((one) => (
              <Stack key={one.id} gap={4} align="center">
                <UnstyledButton
                  component={Link}
                  to={`/aircraft/${one.id}`}
                  viewTransition
                  aria-label={`מטוס ${one.tail_number}`}
                  onClick={(event: React.MouseEvent<HTMLElement>) =>
                    markTransition(
                      "zoom",
                      event.currentTarget.querySelector<HTMLElement>("[data-drawing]"),
                    )
                  }
                >
                  <Stack gap={2} align="center">
                    <div data-drawing style={{ display: "inline-flex" }}>
                      <AircraftIcon
                        tool={one.tool_name}
                        size={96}
                        color={one.serviceable ? OUTLINE : FAULT}
                      />
                    </div>
                    <Text fw={600} size="sm" dir="ltr">
                      {one.tail_number}
                    </Text>
                    <Text size="sm" fw={600} c={one.serviceable ? FINE : FAULT}>
                      {one.serviceable ? "תקין" : "לא שמיש"}
                    </Text>
                  </Stack>
                </UnstyledButton>
                {actions?.(one)}
              </Stack>
            ))}
          </Group>
        </Stack>
      ))}
    </Stack>
  );
}
