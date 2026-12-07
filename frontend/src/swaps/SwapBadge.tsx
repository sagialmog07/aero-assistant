import { Badge } from "@mantine/core";

import type { components } from "../api/schema";

/** On a position whose person asked to be replaced. */
export function SwapBadge({
  position,
}: {
  position: components["schemas"]["PositionOut"];
}) {
  if (!position.swap_requested) return null;
  return (
    <Badge size="xs" color="orange" variant="light">
      מבקש/ת חילוף
    </Badge>
  );
}
