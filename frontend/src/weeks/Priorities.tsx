import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Group,
  Modal,
  NumberInput,
  Select,
  Stack,
  Text,
  Title,
  Tooltip,
} from "@mantine/core";
import { IconPlus, IconTrash } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { useToolChoices } from "../pages/shared/certifications";
import { prioritiesKey, usePriorities } from "./priorityQuery";
import { describe, REASONS, shiftLabel } from "./priorityText";
import { useAllUsers } from "./usersQuery";
import { formatDayHeader, toLocalDate, weekDays } from "./weekDates";

type Priority = components["schemas"]["PriorityOut"];
type Kind = Priority["kind"];
type ShiftOut = components["schemas"]["ShiftOut"];

const KINDS: { value: Kind; label: string }[] = [
  { value: "person_on_shift", label: "עובד במשמרת" },
  { value: "person_not_on_day", label: "עובד לא ביום" },
  { value: "certified_on_shift", label: "מוסמכים במשמרת" },
  { value: "not_days_in_a_row", label: "לא יומיים ברצף" },
];

/**
 * The coordinator's wishes for the week (D18). The scheduler follows them where the rules
 * allow; each shows whether the roster as it is now meets it, and why not.
 */
export function PrioritiesPanel({ weekStart, shifts }: { weekStart: string; shifts: ShiftOut[] }) {
  const queryClient = useQueryClient();
  const query = usePriorities(weekStart, true);
  const [adding, setAdding] = useState(false);

  const remove = useMutation({
    mutationFn: (id: number) =>
      unwrap(
        api.DELETE("/weeks/{week_start}/priorities/{priority_id}", {
          params: { path: { week_start: weekStart, priority_id: id } },
        }),
      ),
    // Also after a refusal (already deleted elsewhere), to show the list as it is.
    onSettled: () => queryClient.invalidateQueries({ queryKey: prioritiesKey(weekStart) }),
  });

  const priorities = query.data?.priorities ?? [];
  const met = priorities.filter((priority) => priority.met).length;

  return (
    <Card withBorder p="sm" mt="lg">
      <Stack gap="sm">
        <Group justify="space-between">
          <Group gap="xs">
            <Title order={3} size="h5">
              עדיפויות לשבוע
            </Title>
            {priorities.length > 0 && (
              <Badge color={met === priorities.length ? "green" : "orange"}>
                מתקיימות {met}/{priorities.length}
              </Badge>
            )}
          </Group>
          <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} onClick={() => setAdding(true)}>
            הוספת עדיפות
          </Button>
        </Group>
        <ErrorNote error={query.error ?? remove.error} />
        {query.isSuccess && priorities.length === 0 && (
          <Text size="sm" c="dimmed">
            אין עדיפויות לשבוע. השיבוץ יתחשב בהן בלי להשאיר עמדה ריקה.
          </Text>
        )}
        {priorities.map((priority) => (
          <Group key={priority.id} justify="space-between" wrap="nowrap" align="flex-start">
            <Stack gap={2}>
              <Text size="sm">{describe(priority)}</Text>
              {priority.reason && (
                <Text size="xs" c="dimmed">
                  {REASONS[priority.reason]}
                </Text>
              )}
            </Stack>
            <Group gap="xs" wrap="nowrap">
              <Badge color={priority.met ? "green" : "red"} variant="light">
                {priority.met ? "מתקיימת" : "לא מתקיימת"}
              </Badge>
              <Tooltip label="מחיקה">
                <ActionIcon
                  variant="subtle"
                  color="red"
                  aria-label={`מחיקת ${describe(priority)}`}
                  disabled={remove.isPending}
                  onClick={() => remove.mutate(priority.id)}
                >
                  <IconTrash size={16} />
                </ActionIcon>
              </Tooltip>
            </Group>
          </Group>
        ))}
      </Stack>
      {adding && <AddPriorityModal weekStart={weekStart} shifts={shifts} onClose={() => setAdding(false)} />}
    </Card>
  );
}

function AddPriorityModal({
  weekStart,
  shifts,
  onClose,
}: {
  weekStart: string;
  shifts: ShiftOut[];
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<Kind>("person_on_shift");
  const [employee, setEmployee] = useState<string | null>(null);
  const [shift, setShift] = useState<string | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const [pickedTool, setPickedTool] = useState<string | null>(null);
  const tools = useToolChoices();
  const [count, setCount] = useState<number>(1);

  const usersQuery = useAllUsers();
  const people = (usersQuery.data ?? [])
    .filter((user) => !user.deactivated)
    .map((user) => ({ value: String(user.employee_id), label: `${user.first_name} ${user.last_name}` }));
  const shiftOptions = shifts
    .filter((s) => !s.cancellation)
    .sort((a, b) => a.report_at.localeCompare(b.report_at))
    .map((s) => ({ value: String(s.id), label: shiftLabel(s) }));
  const dayOptions = weekDays(weekStart).map((date) => ({
    value: toLocalDate(date),
    label: formatDayHeader(date),
  }));

  // Until another is picked, people certified for the shift's own tool.
  const shiftTool = shifts.find((s) => String(s.id) === shift)?.tool_id;
  const certification =
    pickedTool ?? (tools.some((tool) => tool.id === shiftTool) ? String(shiftTool) : null);

  const needsPerson = kind !== "certified_on_shift";
  const needsShift = kind === "person_on_shift" || kind === "certified_on_shift";
  const ready =
    (!needsPerson || employee !== null) &&
    (!needsShift || shift !== null) &&
    (kind !== "person_not_on_day" || day !== null) &&
    (kind !== "certified_on_shift" || certification !== null);

  const add = useMutation({
    mutationFn: () => {
      const params = { path: { week_start: weekStart } };
      const employee_id = Number(employee);
      const shift_id = Number(shift);
      switch (kind) {
        case "person_on_shift":
          return unwrap(api.POST("/weeks/{week_start}/priorities", { params, body: { kind, employee_id, shift_id } }));
        case "person_not_on_day":
          return unwrap(api.POST("/weeks/{week_start}/priorities", { params, body: { kind, employee_id, day: day! } }));
        case "certified_on_shift":
          return unwrap(
            api.POST("/weeks/{week_start}/priorities", {
              params,
              body: { kind, shift_id, certification_tool_id: Number(certification), count },
            }),
          );
        case "not_days_in_a_row":
          return unwrap(api.POST("/weeks/{week_start}/priorities", { params, body: { kind, employee_id } }));
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: prioritiesKey(weekStart) });
      onClose();
    },
  });

  return (
    <Modal opened onClose={onClose} title="הוספת עדיפות לשבוע">
      <Stack>
        <Select
          label="סוג"
          data={KINDS}
          value={kind}
          allowDeselect={false}
          onChange={(value) => value && setKind(value as Kind)}
        />
        {needsPerson && (
          <Select
            label="עובד"
            searchable
            data={people}
            value={employee}
            onChange={setEmployee}
            nothingFoundMessage="לא נמצא"
          />
        )}
        {needsShift && (
          <Select
            label="משמרת"
            data={shiftOptions}
            value={shift}
            onChange={setShift}
            nothingFoundMessage="אין משמרות בשבוע"
          />
        )}
        {kind === "person_not_on_day" && <Select label="יום" data={dayOptions} value={day} onChange={setDay} />}
        {kind === "certified_on_shift" && (
          <Group grow>
            <Select
              label="הסמכה"
              data={tools.map((tool) => ({ value: String(tool.id), label: tool.name }))}
              value={certification}
              onChange={setPickedTool}
            />
            <NumberInput
              label="לפחות"
              min={1}
              max={10}
              value={count}
              onChange={(value) => setCount(typeof value === "number" ? value : 1)}
            />
          </Group>
        )}
        <Text size="xs" c="dimmed">
          עדיפות היא משאלה: השיבוץ מתחשב בה, אבל לא משאיר בגללה עמדה ריקה ולא עובר על אף כלל.
        </Text>
        <ErrorNote error={usersQuery.error ?? add.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            ביטול
          </Button>
          <Button disabled={!ready} loading={add.isPending} onClick={() => add.mutate()}>
            הוספה
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
