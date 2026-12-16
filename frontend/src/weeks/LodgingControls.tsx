import { ActionIcon, Text, Tooltip } from "@mantine/core";
import { IconBed } from "@tabler/icons-react";

import type { components } from "../api/schema";

type PositionOut = components["schemas"]["PositionOut"];

/** "(לינה)" next to the name of a person the company pays a room for. */
export function LodgingBadge({ position }: { position: PositionOut }) {
  if (!position.lodging) return null;
  return (
    <Text span size="xs" c="teal.8" fw={600}>
      (לינה)
    </Text>
  );
}

/** A manager's switch: give the person on a position a paid room, or take it back. */
export function LodgingToggle({
  position,
  onToggle,
}: {
  position: PositionOut;
  onToggle: (lodging: boolean) => void;
}) {
  if (!position.person) return null;
  const name = `${position.person.first_name} ${position.person.last_name}`;
  const label = position.lodging ? `הסר לינה מ${name}` : `הוסף לינה ל${name}`;
  return (
    <Tooltip label={label}>
      <ActionIcon
        size="xs"
        variant={position.lodging ? "filled" : "subtle"}
        color="teal"
        aria-label={label}
        aria-pressed={position.lodging}
        onClick={() => onToggle(!position.lodging)}
      >
        <IconBed size={14} />
      </ActionIcon>
    </Tooltip>
  );
}
