import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  Stack,
  Text,
  Title,
  Tooltip,
} from "@mantine/core";
import { IconSend, IconUserMinus } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate, useParams } from "react-router";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { useMe } from "../auth/session";
import { AssignModal } from "../weeks/AssignModal";
import { RunSchedulerButton } from "../weeks/RunScheduler";
import { WarningsPanel } from "../weeks/WarningsPanel";
import {
  formatDayHeader,
  formatWeekRange,
  weekDays,
  weekStartFor,
} from "../weeks/weekDates";

type ShiftOut = components["schemas"]["ShiftOut"];
type PositionOut = components["schemas"]["PositionOut"];

const PLATFORM: Record<string, string> = { "2c": "2C", "3b": "3B" };
const ROLE: Record<string, string> = { operator: "מפעיל", technician: "טכנאי" };

function roleName(pos: PositionOut): string {
  const base = ROLE[pos.job_role] ?? pos.job_role;
  if (pos.position === 1) {
    return pos.job_role === "operator" ? "מנהל משמרת" : "מוביל טכני";
  }
  return `${base} ${pos.position}`;
}

export function WeekPlanPage() {
  const me = useMe();
  const { which } = useParams<{ which: string }>();
  const resolved = (which === "current" || which === "next") ? which : "current";
  const weekStart = weekStartFor(resolved);
  const queryClient = useQueryClient();

  const shiftsQuery = useQuery({
    queryKey: ["shifts", weekStart],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/shifts", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    enabled: !!me.data,
  });

  const warningsQuery = useQuery({
    queryKey: ["warnings", weekStart],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/warnings", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    enabled: !!me.data,
  });

  const publicationQuery = useQuery({
    queryKey: ["publication", weekStart],
    queryFn: async () => {
      const { data, response } = await api.GET("/weeks/{week_start}/publication", {
        params: { path: { week_start: weekStart } },
      });
      if (response.status === 404) return null;
      return data ?? null;
    },
    enabled: !!me.data,
  });

  const [publishConfirm, setPublishConfirm] = useState(false);

  const publishMutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/weeks/{week_start}/publish", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["publication", weekStart] });
      setPublishConfirm(false);
    },
  });

  const [assignTarget, setAssignTarget] = useState<{
    shift: ShiftOut;
    slot: PositionOut;
  } | null>(null);

  const [removeTarget, setRemoveTarget] = useState<{
    shift: ShiftOut;
    slot: PositionOut;
  } | null>(null);

  const removeMutation = useMutation({
    mutationFn: ({ shift, slot }: { shift: ShiftOut; slot: PositionOut }) =>
      unwrap(
        api.DELETE("/shifts/{shift_id}/positions/{slot_id}/person", {
          params: {
            path: { shift_id: shift.id, slot_id: slot.slot_id },
            query: { employee_id: slot.person!.employee_id },
          },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      setRemoveTarget(null);
    },
  });

  const days = weekDays(weekStart);
  const shifts = shiftsQuery.data ?? [];

  if (me.data && me.data.permission_role !== "manager") {
    return <Navigate to="/" replace />;
  }

  function shiftsForDay(day: Date): ShiftOut[] {
    const dayStr = day.toDateString();
    return shifts
      .filter((s) => !s.cancellation && new Date(s.report_at).toDateString() === dayStr)
      .sort((a, b) => new Date(a.report_at).getTime() - new Date(b.report_at).getTime());
  }

  return (
    <Stack maw={900}>
      <Group justify="space-between" wrap="nowrap">
        <Stack gap={4}>
          <Title order={2}>תכנון שבועי — {formatWeekRange(weekStart)}</Title>
          {publicationQuery.data != null && (
            <Text size="xs" c="dimmed">
              פורסם ב-{new Date(publicationQuery.data.published_at).toLocaleString("he-IL", { timeZone: "Asia/Jerusalem" })}
            </Text>
          )}
        </Stack>
        <Group gap="xs" wrap="nowrap">
          <Button
            leftSection={<IconSend size={16} />}
            variant={publicationQuery.data != null ? "light" : "filled"}
            onClick={() => setPublishConfirm(true)}
          >
            {publicationQuery.data != null ? "פרסם שוב" : "שלח פרסום"}
          </Button>
          <RunSchedulerButton weekStart={weekStart} />
        </Group>
      </Group>

      <ErrorNote error={shiftsQuery.error} />
      {shiftsQuery.isLoading && <Loader size="sm" />}

      {days.map((day) => {
        const dayShifts = shiftsForDay(day);
        return (
          <div key={day.toISOString()}>
            <Text size="sm" fw={600} c="dimmed" mt="md" mb="xs">
              {formatDayHeader(day)}
            </Text>
            {dayShifts.length === 0 ? (
              <Text size="sm" c="dimmed" ps="sm">
                אין משמרות
              </Text>
            ) : (
              <Stack gap="sm">
                {dayShifts.map((shift) => (
                  <ShiftPlanCard
                    key={shift.id}
                    shift={shift}
                    onAssign={(slot) => setAssignTarget({ shift, slot })}
                    onRemove={(slot) => setRemoveTarget({ shift, slot })}
                  />
                ))}
              </Stack>
            )}
          </div>
        );
      })}

      {warningsQuery.data && (
        <WarningsPanel warnings={warningsQuery.data} />
      )}

      {assignTarget && (
        <AssignModal
          shift={assignTarget.shift}
          slot={assignTarget.slot}
          weekStart={weekStart}
          onClose={() => setAssignTarget(null)}
        />
      )}

      <Modal
        opened={publishConfirm}
        onClose={() => setPublishConfirm(false)}
        title="פרסום הסידור"
      >
        <Stack>
          <Text size="sm">
            {publicationQuery.data
              ? "הסידור כבר פורסם. פרסום נוסף יעדכן את העובדים עם הגרסה הנוכחית."
              : "לאחר הפרסום, כל העובדים יוכלו לראות את הסידור לשבוע זה."}
          </Text>
          <ErrorNote error={publishMutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setPublishConfirm(false)}>
              ביטול
            </Button>
            <Button
              leftSection={<IconSend size={16} />}
              loading={publishMutation.isPending}
              onClick={() => publishMutation.mutate()}
            >
              {publicationQuery.data != null ? "פרסם שוב" : "שלח פרסום"}
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={removeTarget !== null}
        onClose={() => setRemoveTarget(null)}
        title="הסרת עובד ממשמרת"
      >
        {removeTarget && (
          <Stack>
            <Text size="sm">
              האם להסיר את {removeTarget.slot.person?.first_name}{" "}
              {removeTarget.slot.person?.last_name} מ
              {roleName(removeTarget.slot)}?
            </Text>
            <ErrorNote error={removeMutation.error} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setRemoveTarget(null)}>
                ביטול
              </Button>
              <Button
                color="red"
                loading={removeMutation.isPending}
                onClick={() => removeMutation.mutate(removeTarget)}
              >
                הסר
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  );
}

function ShiftPlanCard({
  shift,
  onAssign,
  onRemove,
}: {
  shift: ShiftOut;
  onAssign: (slot: PositionOut) => void;
  onRemove: (slot: PositionOut) => void;
}) {
  return (
    <Card withBorder p="sm">
      <Group justify="space-between" mb="sm" wrap="nowrap">
        <Group gap="xs">
          <Text fw={600} size="sm">
            {formatTime(shift.report_at)}–{formatTime(shift.end_at)}
          </Text>
          <Badge size="sm" variant="light">
            {PLATFORM[shift.platform] ?? shift.platform}
          </Badge>
        </Group>
        <Text size="sm" c="dimmed" truncate style={{ maxWidth: 200 }}>
          {shift.location}
        </Text>
      </Group>

      <Stack gap={6}>
        {shift.positions.map((pos) => (
          <PositionRow
            key={pos.slot_id}
            pos={pos}
            onAssign={() => onAssign(pos)}
            onRemove={() => onRemove(pos)}
          />
        ))}
      </Stack>
    </Card>
  );
}

function PositionRow({
  pos,
  onAssign,
  onRemove,
}: {
  pos: PositionOut;
  onAssign: () => void;
  onRemove: () => void;
}) {
  return (
    <Group justify="space-between" gap="xs" wrap="nowrap" ps="xs">
      <Text size="sm" c="dimmed" style={{ minWidth: 120 }}>
        {roleName(pos)}:
      </Text>
      {pos.person ? (
        <Group gap={4} wrap="nowrap" style={{ flex: 1 }}>
          <Text size="sm" style={{ flex: 1 }}>
            {pos.person.first_name} {pos.person.last_name}
          </Text>
          <Tooltip label="הסר מהמשמרת">
            <ActionIcon
              size="xs"
              variant="subtle"
              color="red"
              aria-label="הסר מהמשמרת"
              onClick={onRemove}
            >
              <IconUserMinus size={14} />
            </ActionIcon>
          </Tooltip>
        </Group>
      ) : pos.missing ? (
        <Button
          size="compact-xs"
          color="red"
          variant="light"
          onClick={onAssign}
          style={{ flex: 1 }}
        >
          חסר — לחצו לשיבוץ
        </Button>
      ) : (
        <Text size="sm" c="dimmed">
          —
        </Text>
      )}
    </Group>
  );
}

function formatTime(isoString: string): string {
  return new Date(isoString).toLocaleTimeString("he-IL", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Jerusalem",
  });
}
