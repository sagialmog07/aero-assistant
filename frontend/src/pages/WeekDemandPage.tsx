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
import { IconEdit, IconPlus, IconTrash, IconX } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { useMe } from "../auth/session";
import { NoVehicleBadge } from "../weeks/NoVehicleBadge";
import { SequenceBadge } from "../weeks/SequenceBadge";
import { ShiftFormModal } from "../weeks/ShiftFormModal";
import { formatDayHeader, israelDay, nextWeekStart, toLocalDate, weekDays } from "../weeks/weekDates";
import { formatWeekRange } from "../weeks/weekDates";

type ShiftOut = components["schemas"]["ShiftOut"];

const PLATFORM: Record<string, string> = { "2c": "2C", "3b": "3B" };
const ROLE: Record<string, string> = { operator: "מפעיל", technician: "טכנאי" };

function operatorCount(shift: ShiftOut) {
  return shift.positions.filter((p) => p.job_role === "operator").length;
}
function technicianCount(shift: ShiftOut) {
  return shift.positions.filter((p) => p.job_role === "technician").length;
}
function assignedCount(shift: ShiftOut) {
  return shift.positions.filter((p) => p.person !== null).length;
}

function neverAssigned(shift: ShiftOut) {
  return shift.cancellation === null && assignedCount(shift) === 0;
}

export function WeekDemandPage() {
  const me = useMe();
  const weekStart = nextWeekStart();
  const days = weekDays(weekStart);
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

  const [createOpen, setCreateOpen] = useState(false);
  const [editShift, setEditShift] = useState<ShiftOut | null>(null);
  const [cancelShift, setCancelShift] = useState<ShiftOut | null>(null);
  const [deleteShift, setDeleteShift] = useState<ShiftOut | null>(null);

  const cancelMutation = useMutation({
    mutationFn: (shift: ShiftOut) =>
      unwrap(
        api.POST("/shifts/{shift_id}/cancel", {
          params: { path: { shift_id: shift.id }, query: { version: shift.version } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      setCancelShift(null);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (shift: ShiftOut) =>
      api.DELETE("/shifts/{shift_id}", {
        params: { path: { shift_id: shift.id }, query: { version: shift.version } },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      setDeleteShift(null);
    },
  });

  const shifts = shiftsQuery.data ?? [];

  if (me.data && me.data.permission_role !== "manager") {
    return <Navigate to="/" replace />;
  }

  function shiftsForDay(day: Date): ShiftOut[] {
    const dayStr = toLocalDate(day);
    return shifts.filter((s) => israelDay(s.report_at) === dayStr);
  }

  return (
    <Stack maw={800}>
      <Group justify="space-between" wrap="nowrap">
        <Title order={2}>דרישות לקוח — {formatWeekRange(weekStart)}</Title>
        <Button
          leftSection={<IconPlus size={16} />}
          onClick={() => setCreateOpen(true)}
          size="sm"
        >
          משמרת חדשה
        </Button>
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
              <Stack gap="xs">
                {dayShifts.map((shift) => (
                  <ShiftCard
                    key={shift.id}
                    shift={shift}
                    onEdit={() => setEditShift(shift)}
                    onCancel={() => setCancelShift(shift)}
                    onDelete={() => setDeleteShift(shift)}
                  />
                ))}
              </Stack>
            )}
          </div>
        );
      })}

      <ShiftFormModal
        weekStart={weekStart}
        open={createOpen || editShift !== null}
        shift={editShift}
        onClose={() => {
          setCreateOpen(false);
          setEditShift(null);
        }}
      />

      <Modal
        opened={cancelShift !== null}
        onClose={() => setCancelShift(null)}
        title="ביטול משמרת"
      >
        <Stack>
          <Text size="sm">
            האם לבטל את המשמרת? הביטול יפנה את כל העובדים ולא ניתן לבטלו.
          </Text>
          <ErrorNote error={cancelMutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setCancelShift(null)}>
              חזרה
            </Button>
            <Button
              color="red"
              loading={cancelMutation.isPending}
              onClick={() => cancelShift && cancelMutation.mutate(cancelShift)}
            >
              בטל משמרת
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={deleteShift !== null}
        onClose={() => setDeleteShift(null)}
        title="מחיקת משמרת"
      >
        <Stack>
          <Text size="sm">
            האם למחוק את המשמרת לצמיתות? אפשר רק אם לא היו עליה עובדים.
          </Text>
          <ErrorNote error={deleteMutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeleteShift(null)}>
              חזרה
            </Button>
            <Button
              color="red"
              loading={deleteMutation.isPending}
              onClick={() => deleteShift && deleteMutation.mutate(deleteShift)}
            >
              מחק
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}

function ShiftCard({
  shift,
  onEdit,
  onCancel,
  onDelete,
}: {
  shift: ShiftOut;
  onEdit: () => void;
  onCancel: () => void;
  onDelete: () => void;
}) {
  const cancelled = shift.cancellation !== null;
  const ops = operatorCount(shift);
  const techs = technicianCount(shift);
  const filled = assignedCount(shift);
  const total = shift.positions.length;

  return (
    <Card withBorder p="sm" opacity={cancelled ? 0.6 : 1}>
      <Group justify="space-between" wrap="nowrap">
        <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
          <Group gap="xs" wrap="wrap">
            <Text fw={600} size="sm">
              {formatTime(shift.report_at)}–{formatTime(shift.end_at)}
            </Text>
            <Badge size="sm" variant="light">
              {PLATFORM[shift.platform] ?? shift.platform}
            </Badge>
            <SequenceBadge shift={shift} />
            {cancelled && (
              <Badge size="sm" color="red">
                בוטלה
              </Badge>
            )}
            {!cancelled && <NoVehicleBadge shift={shift} />}
          </Group>
          <Text size="sm" c="dimmed" truncate>
            {shift.location}
          </Text>
          <Text size="xs" c="dimmed">
            {ops} {ROLE.operator} + {techs} {ROLE.technician}
            {!cancelled && (
              <> · {filled}/{total} שובצו</>
            )}
          </Text>
        </Stack>
        {!cancelled && (
          <Group gap={4} wrap="nowrap">
            <Tooltip label="ערוך">
              <ActionIcon variant="subtle" size="sm" aria-label="ערוך" onClick={onEdit}>
                <IconEdit size={16} />
              </ActionIcon>
            </Tooltip>
            {neverAssigned(shift) ? (
              <Tooltip label="מחק">
                <ActionIcon variant="subtle" color="red" size="sm" aria-label="מחק" onClick={onDelete}>
                  <IconTrash size={16} />
                </ActionIcon>
              </Tooltip>
            ) : (
              <Tooltip label="בטל משמרת">
                <ActionIcon variant="subtle" color="orange" size="sm" aria-label="בטל משמרת" onClick={onCancel}>
                  <IconX size={16} />
                </ActionIcon>
              </Tooltip>
            )}
          </Group>
        )}
      </Group>
    </Card>
  );
}

function formatTime(isoString: string): string {
  return new Date(isoString).toLocaleTimeString("he-IL", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Jerusalem",
  });
}
