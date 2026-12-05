import { ActionIcon, Button, Group, Select, Stack, Text, TextInput } from "@mantine/core";
import { IconPlus, IconTrash } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { emptyRow, MAX_VEHICLES, type VehicleRow } from "./shiftVehicles";

type ShiftVehicleOut = components["schemas"]["ShiftVehicleOut"];

/** The vehicles that go out on a shift, each with a note for this shift. */
export function VehicleRows({
  rows,
  onChange,
  current,
  error,
}: {
  rows: VehicleRow[];
  onChange: (rows: VehicleRow[]) => void;
  /** The shift's vehicles as saved, so a retired one still shows its name. */
  current: ShiftVehicleOut[];
  error?: string | null;
}) {
  const fleet = useQuery({
    queryKey: ["vehicles", "for-shifts"],
    queryFn: () =>
      unwrap(api.GET("/vehicles", { params: { query: { limit: 100, after_id: undefined } } })),
  });

  const options = (fleet.data?.vehicles ?? []).map((v) => ({
    value: String(v.id),
    label: `${v.name} (${v.plate_number})`,
  }));
  for (const used of current) {
    const value = String(used.vehicle_id);
    if (used.vehicle_id !== null && fleet.data && !options.some((o) => o.value === value)) {
      options.push({ value, label: used.vehicle_name ?? value });
    }
  }
  const set = (index: number, change: Partial<VehicleRow>) =>
    onChange(rows.map((row, i) => (i === index ? { ...row, ...change } : row)));

  return (
    <Stack gap="xs">
      <Text size="sm" fw={500}>
        רכבים
      </Text>
      <ErrorNote error={fleet.error} />
      {rows.map((row, i) => (
        <Group key={i} align="flex-start" wrap="nowrap">
          <Select
            flex={1}
            aria-label={`רכב ${i + 1}`}
            placeholder="בחרו רכב"
            data={options}
            value={row.vehicle_id}
            onChange={(value) => set(i, { vehicle_id: value })}
          />
          <TextInput
            flex={1}
            aria-label={`הערה לרכב ${i + 1}`}
            placeholder="הערה לרכב, למשל לחבר קרון"
            maxLength={200}
            value={row.note}
            onChange={(event) => set(i, { note: event.currentTarget.value })}
          />
          <ActionIcon
            color="red"
            variant="light"
            aria-label={`הסרת רכב ${i + 1}`}
            onClick={() => onChange(rows.filter((_, j) => j !== i))}
          >
            <IconTrash size={16} />
          </ActionIcon>
        </Group>
      ))}
      {rows.length < MAX_VEHICLES && (
        <Button
          variant="light"
          leftSection={<IconPlus size={14} />}
          size="xs"
          onClick={() => onChange([...rows, emptyRow()])}
        >
          הוסף רכב
        </Button>
      )}
      {error && (
        <Text size="sm" c="red">
          {error}
        </Text>
      )}
    </Stack>
  );
}
