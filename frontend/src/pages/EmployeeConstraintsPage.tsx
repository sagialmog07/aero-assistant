import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  NumberInput,
  Stack,
  Text,
  Title,
  Tooltip,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconEdit, IconPlus, IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate, useParams } from "react-router";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { useMe } from "../auth/session";
import { ErrorNote } from "../layout/ErrorNote";
import { ConstraintFormModal } from "../weeks/ConstraintFormModal";
import { formatWeekRange, isPastWeek, localDay, weekFrom } from "../weeks/weekDates";
import { MANAGER_SHIFTS_NOTE } from "./managerShifts";

type ConstraintOut = components["schemas"]["ConstraintOut"];
type PreferenceOut = components["schemas"]["PreferenceOut"];

const DAYS_HE: Record<string, string> = {
  "0": "ראשון",
  "1": "שני",
  "2": "שלישי",
  "3": "רביעי",
  "4": "חמישי",
  "5": "שישי",
  "6": "שבת",
};

function dayName(dateStr: string): string {
  return DAYS_HE[String(localDay(dateStr).getDay())] ?? dateStr;
}

function formatDT(iso: string): string {
  return new Date(iso).toLocaleString("he-IL", {
    timeZone: "Asia/Jerusalem",
    day: "numeric",
    month: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function EmployeeConstraintsPage() {
  const me = useMe();
  const { which, employeeId } = useParams<{ which: string; employeeId: string }>();
  const weekStart = weekFrom(which, "current");
  const past = isPastWeek(weekStart);
  const empId = Number(employeeId);
  const queryClient = useQueryClient();
  const qk = ["employee-week", weekStart, empId];

  const weekQuery = useQuery({
    queryKey: qk,
    queryFn: () =>
      unwrap(
        api.GET("/employees/{employee_id}/weeks/{week_start}", {
          params: { path: { employee_id: empId, week_start: weekStart } },
        }),
      ),
    enabled: !!me.data && !isNaN(empId),
  });

  const [addConstraintOpen, setAddConstraintOpen] = useState(false);
  const [editConstraint, setEditConstraint] = useState<ConstraintOut | null>(null);
  const [deleteConstraint, setDeleteConstraint] = useState<ConstraintOut | null>(null);

  const deleteConstraintMutation = useMutation({
    mutationFn: (c: ConstraintOut) =>
      unwrap(
        api.DELETE("/constraints/{constraint_id}", {
          params: {
            path: { constraint_id: c.id },
            query: { version: c.version },
          },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk });
      setDeleteConstraint(null);
    },
  });

  const deletePreferenceMutation = useMutation({
    mutationFn: (p: PreferenceOut) =>
      unwrap(
        api.DELETE("/preferences/{preference_id}", {
          params: {
            path: { preference_id: p.id },
            query: { version: p.version },
          },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk });
    },
  });

  // Desired shifts (manager override)
  const desiredForm = useForm({ initialValues: { desired: 0 } });
  const desiredMutation = useMutation({
    mutationFn: (desired: number) =>
      unwrap(
        api.PUT("/employees/{employee_id}/weeks/{week_start}/desired-shifts", {
          params: { path: { employee_id: empId, week_start: weekStart } },
          body: {
            count: desired,
            version: weekQuery.data?.submission_version ?? null,
          },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk }),
  });

  if (me.data && me.data.permission_role !== "manager") {
    return <Navigate to="/" replace />;
  }

  const week = weekQuery.data;

  return (
    <Stack maw={700}>
      <Title order={2}>
        {formatWeekRange(weekStart)}
        {week && (
          <Text span size="lg" fw={400} c="dimmed" ms="xs">
            — {week.constraints[0]?.employee_id ?? empId}
          </Text>
        )}
      </Title>

      <ErrorNote error={weekQuery.error} />
      {weekQuery.isLoading && <Loader size="sm" />}

      {week && (
        <>
          <Group>
            <Badge color={week.submitted ? "green" : "gray"} variant="light">
              {week.submitted ? "שלח" : "לא שלח"}
            </Badge>
            {week.deadline && (
              <Text size="sm" c="dimmed">
                מועד אחרון: {formatDT(week.deadline)}
              </Text>
            )}
          </Group>

          {/* Constraints */}
          <Stack gap="xs">
            <Group justify="space-between">
              <Text fw={600}>אילוצים</Text>
              {!past && (
                <Button
                  size="compact-sm"
                  leftSection={<IconPlus size={14} />}
                  onClick={() => setAddConstraintOpen(true)}
                >
                  הוסף אילוץ
                </Button>
              )}
            </Group>

            {week.constraints.length === 0 ? (
              <Text size="sm" c="dimmed">
                אין אילוצים
              </Text>
            ) : (
              week.constraints.map((c) => (
                <Card key={c.id} withBorder p="sm">
                  <Group justify="space-between" wrap="nowrap">
                    <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
                      <Text size="sm" fw={500}>
                        {formatDT(c.start_at)} – {formatDT(c.end_at)}
                      </Text>
                      <Text size="sm">{c.reason}</Text>
                      {c.details && (
                        <Text size="xs" c="dimmed">
                          {c.details}
                        </Text>
                      )}
                      {c.set_by_manager && (
                        <Badge size="xs" variant="dot" color="blue">
                          נקבע על ידי מנהל
                        </Badge>
                      )}
                      {c.replaced_by_owner && (
                        <Badge size="xs" variant="dot" color="orange">
                          העובד שינה
                        </Badge>
                      )}
                    </Stack>
                    <Group gap={4} wrap="nowrap" display={past ? "none" : undefined}>
                      <Tooltip label="ערוך">
                        <ActionIcon
                          size="sm"
                          variant="subtle"
                          aria-label="ערוך אילוץ"
                          onClick={() => setEditConstraint(c)}
                        >
                          <IconEdit size={15} />
                        </ActionIcon>
                      </Tooltip>
                      <Tooltip label="מחק">
                        <ActionIcon
                          size="sm"
                          variant="subtle"
                          color="red"
                          aria-label="מחק אילוץ"
                          onClick={() => setDeleteConstraint(c)}
                        >
                          <IconTrash size={15} />
                        </ActionIcon>
                      </Tooltip>
                    </Group>
                  </Group>
                </Card>
              ))
            )}
          </Stack>

          {/* Preferences */}
          <Stack gap="xs">
            <Text fw={600}>ימים מועדפים</Text>
            {week.preferences.length === 0 ? (
              <Text size="sm" c="dimmed">
                אין העדפות
              </Text>
            ) : (
              <Group gap="xs">
                {week.preferences.map((p) => (
                  <Badge
                    key={p.id}
                    variant="light"
                    size="lg"
                    rightSection={
                      past ? undefined : <ActionIcon
                        size="xs"
                        variant="transparent"
                        color="gray"
                        aria-label="מחק העדפה"
                        onClick={() => deletePreferenceMutation.mutate(p)}
                      >
                        ×
                      </ActionIcon>
                    }
                  >
                    {dayName(p.day)}{p.note ? ` — ${p.note}` : ""}
                  </Badge>
                ))}
              </Group>
            )}
          </Stack>

          {/* Manager desired shifts override */}
          {week.general_manager ? (
            <Text size="sm" c="dimmed">
              {MANAGER_SHIFTS_NOTE}
            </Text>
          ) : (
            <Stack gap="xs">
              <Text fw={600}>משמרות רצויות (קביעת מנהל)</Text>
              <Group>
                <NumberInput
                  min={0}
                  max={7}
                  disabled={past}
                  style={{ width: 100 }}
                  defaultValue={week.manager_desired_shifts ?? week.desired_shifts ?? 0}
                  {...desiredForm.getInputProps("desired")}
                />
                <Button
                  size="sm"
                  disabled={past}
                  loading={desiredMutation.isPending}
                  onClick={() => desiredMutation.mutate(desiredForm.values.desired)}
                >
                  קבע
                </Button>
              </Group>
              <ErrorNote error={desiredMutation.error} />
            </Stack>
          )}

          {/* Absences */}
          {week.absences.length > 0 && (
            <Stack gap="xs">
              <Text fw={600}>היעדרויות מאושרות</Text>
              {week.absences.map((a) => (
                <Card key={a.id} withBorder p="sm">
                  <Text size="sm">
                    {formatDT(a.start_at)} – {formatDT(a.end_at)}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {a.reason}
                  </Text>
                </Card>
              ))}
            </Stack>
          )}
        </>
      )}

      <ConstraintFormModal
        key={`constraint-${editConstraint?.id ?? "new"}`}
        opened={addConstraintOpen || editConstraint !== null}
        onClose={() => {
          setAddConstraintOpen(false);
          setEditConstraint(null);
        }}
        constraint={editConstraint ?? undefined}
        employeeId={empId}
        queryKey={qk}
      />

      <Modal
        opened={deleteConstraint !== null}
        onClose={() => setDeleteConstraint(null)}
        title="מחיקת אילוץ"
      >
        <Stack>
          <Text size="sm">האם למחוק את האילוץ?</Text>
          <ErrorNote error={deleteConstraintMutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeleteConstraint(null)}>
              ביטול
            </Button>
            <Button
              color="red"
              loading={deleteConstraintMutation.isPending}
              onClick={() => deleteConstraint && deleteConstraintMutation.mutate(deleteConstraint)}
            >
              מחק
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
