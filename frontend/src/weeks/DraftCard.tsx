/** One saved roster as it would be if applied now: how it compares, what it changes, and
 * what has to be confirmed first.
 */
import { Alert, Box, Button, Card, Checkbox, Group, Stack, Text } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";
import { useState } from "react";

import type { components } from "../api/schema";
import { formatDateTime } from "../lib/dates";
import { shiftName } from "./optionShifts";
import { describe } from "./priorityText";
import { roleName } from "./shiftText";

type ShiftOut = components["schemas"]["ShiftOut"];
type PreviewOut = components["schemas"]["PreviewOut"];
type Priority = components["schemas"]["PriorityOut"];
type Person = components["schemas"]["PersonOut"];
export type Confirmations = Pick<
  components["schemas"]["ApplyDraft"],
  "confirm_unavailable" | "confirm_short_break" | "worker_agreed"
>;

const BLOCKED: Record<PreviewOut["blocked"][number]["reason"], string> = {
  deactivated: "הושבת מאז",
  not_qualified: "אין כבר התאמה לעמדה",
  overlap: "כבר במשמרת חופפת",
  position_gone: "העמדה כבר לא קיימת",
  shift_cancelled: "המשמרת בוטלה",
  shift_started: "המשמרת כבר התחילה",
  shared_lead_gone: "אי אפשר יותר לשתף את ההובלה",
};

const name = (person: Person) => `${person.first_name} ${person.last_name}`;

export function DraftCard({
  preview,
  shifts,
  priorities,
  applying,
  disabled,
  onApply,
}: {
  preview: PreviewOut;
  shifts: ShiftOut[];
  priorities: Priority[];
  applying: boolean;
  disabled: boolean;
  onApply: (confirmed: Confirmations) => void;
}) {
  const [unavailable, setUnavailable] = useState(false);
  const [shortBreak, setShortBreak] = useState(false);
  const [agreed, setAgreed] = useState(false);
  const waiting =
    (preview.unavailable.length > 0 && !unavailable) ||
    (preview.short_breaks.length > 0 && !(shortBreak && agreed));
  const added = preview.placements.filter((p) => p.changed).length;
  const changes = added + preview.removed.length;
  const drivers = preview.missing_drivers.reduce((sum, w) => sum + w.c1 + w.regular, 0);
  const unmet = priorities.filter((p) => preview.unmet_priority_ids.includes(p.id));
  const ids = [...new Set([...preview.placements, ...preview.missing].map((p) => p.shift_id))];

  return (
    <Card role="article" aria-label={`טיוטה ${preview.name}`} p="sm">
      <Stack gap="xs">
        <Text fw={700} dir="auto">
          {preview.name}
        </Text>

        {preview.unavailable.length > 0 && (
          <Alert color="yellow" title="נוסף מאז השמירה" icon={<IconAlertTriangle size={16} />}>
            {preview.unavailable.map((u) => (
              <Text key={`${u.shift_id}-${u.person.employee_id}-${u.start_at}`} size="xs">
                {name(u.person)}: {u.kind === "absence" ? "היעדרות" : "אילוץ"}{" "}
                {formatDateTime(u.start_at)} – {formatDateTime(u.end_at)}
              </Text>
            ))}
            <Checkbox
              mt="xs"
              label="לשבץ למרות אילוץ או היעדרות"
              checked={unavailable}
              onChange={(e) => setUnavailable(e.currentTarget.checked)}
            />
          </Alert>
        )}
        {preview.short_breaks.length > 0 && (
          <Alert color="orange" title="מנוחה קצרה" icon={<IconAlertTriangle size={16} />}>
            {preview.short_breaks.map((b) => (
              <Text
                key={`${b.shift_id}-${b.person.employee_id}-${b.other_shift_id}`}
                size="xs"
                c={b.level === "red" ? "red" : undefined}
              >
                {name(b.person)}: {Math.floor(b.minutes / 60)} שעות ו־{b.minutes % 60} דקות,{" "}
                {shiftName(shifts, b.shift_id)}
              </Text>
            ))}
            <Checkbox
              mt="xs"
              label="לשבץ למרות מנוחה קצרה"
              checked={shortBreak}
              onChange={(e) => setShortBreak(e.currentTarget.checked)}
            />
            <Checkbox
              mt="xs"
              label="העובדים הסכימו"
              checked={agreed}
              onChange={(e) => setAgreed(e.currentTarget.checked)}
            />
          </Alert>
        )}

        <Button
          loading={applying}
          disabled={disabled || waiting || changes === 0}
          onClick={() =>
            onApply({
              confirm_unavailable: unavailable,
              confirm_short_break: shortBreak,
              worker_agreed: agreed,
            })
          }
          aria-label={`החל את הטיוטה ${preview.name}`}
        >
          {changes === 0 ? "זהה לסידור הנוכחי" : "החל את הטיוטה"}
        </Button>

        <Box>
          <Line label="עמדות מאוישות" value={preview.placements.length} />
          <Line label="עמדות חסרות" value={preview.missing.length} bad={preview.missing.length > 0} />
          <Line
            label="מתחת לחוזה"
            value={preview.below_contract.length}
            bad={preview.below_contract.length > 0}
          />
          {preview.below_contract.length > 0 && (
            <Text size="xs" c="dimmed">
              {preview.below_contract
                .map((b) => `${name(b.person)} (${b.held}/${b.contract})`)
                .join(", ")}
            </Text>
          )}
          {preview.priorities_total > 0 && (
            <Line
              label="עדיפויות שמתקיימות"
              value={`${preview.priorities_met}/${preview.priorities_total}`}
              bad={preview.priorities_met < preview.priorities_total}
            />
          )}
          {unmet.map((priority) => (
            <Text key={priority.id} size="xs" c="dimmed">
              לא מתקיימת: {describe(priority)}
            </Text>
          ))}
          <Line label="נהגים חסרים" value={drivers} bad={drivers > 0} />
          <Line label="ימים מועדפים שהתקבלו" value={preview.preferred_days_met} />
          <Line label="שיבוצים שיתווספו" value={added} />
          <Line label="שיבוצים שיוסרו" value={preview.removed.length} />
        </Box>

        {preview.removed.map((r) => (
          <Text key={`${r.shift_id}-${r.job_role}-${r.position}`} size="xs" c="dimmed">
            יוסר: {name(r.person)}, {roleName(r.job_role, r.position)},{" "}
            {shiftName(shifts, r.shift_id)}
          </Text>
        ))}
        {preview.blocked.map((b) => (
          <Text key={`${b.shift_id}-${b.job_role}-${b.position}`} size="xs" c="red">
            יישאר ריק: {name(b.person)}, {roleName(b.job_role, b.position)},{" "}
            {shiftName(shifts, b.shift_id)} ({BLOCKED[b.reason]})
          </Text>
        ))}

        <Box>
          {ids.map((id) => (
            <Box key={id} mt="xs">
              <Text size="xs" fw={700}>
                {shiftName(shifts, id)}
              </Text>
              {preview.placements
                .filter((p) => p.shift_id === id)
                .map((p) => (
                  <Text
                    key={p.slot_id}
                    size="xs"
                    px={4}
                    bg={p.changed ? "yellow.2" : undefined}
                    c={p.changed ? "black" : undefined}
                    data-differs={p.changed || undefined}
                  >
                    {roleName(p.job_role, p.position)}: {name(p.person)}
                  </Text>
                ))}
              {preview.missing
                .filter((m) => m.shift_id === id)
                .map((m) => (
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
