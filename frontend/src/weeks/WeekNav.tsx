import { Button, Group } from "@mantine/core";
import { IconChevronLeft, IconChevronRight } from "@tabler/icons-react";
import { Link } from "react-router";

import { addWeeks, currentWeekStart, weekSegment } from "./weekDates";

/** Moves between weeks. `to` builds the screen's address for a week. */
export function WeekNav({
  weekStart,
  to,
}: {
  weekStart: string;
  to: (segment: string) => string;
}) {
  const link = (week: string) => to(weekSegment(week));
  return (
    <Group gap="xs">
      {/* The app is right-to-left: earlier weeks are to the right. */}
      <Button
        component={Link}
        viewTransition
        to={link(addWeeks(weekStart, -1))}
        variant="default"
        size="compact-sm"
        leftSection={<IconChevronRight size={14} />}
      >
        לשבוע הקודם
      </Button>
      {weekStart !== currentWeekStart() && (
        <Button component={Link} viewTransition to={to("current")} variant="subtle" size="compact-sm">
          לשבוע הנוכחי
        </Button>
      )}
      <Button
        component={Link}
        viewTransition
        to={link(addWeeks(weekStart, 1))}
        variant="default"
        size="compact-sm"
        rightSection={<IconChevronLeft size={14} />}
      >
        לשבוע שאחרי
      </Button>
    </Group>
  );
}
