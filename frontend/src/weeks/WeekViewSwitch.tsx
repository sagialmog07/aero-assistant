import { SegmentedControl } from "@mantine/core";

import type { WeekView } from "./weekView";

export function WeekViewSwitch({
  view,
  onChange,
}: {
  view: WeekView;
  onChange: (view: WeekView) => void;
}) {
  return (
    <SegmentedControl
      size="xs"
      aria-label="תצוגה"
      data={[
        { value: "list", label: "רשימה" },
        { value: "columns", label: "עמודות" },
      ]}
      value={view}
      onChange={(value) => onChange(value as WeekView)}
    />
  );
}
