import {
  ActionIcon,
  Alert,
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
import { IconEdit, IconInfoCircle, IconPlus, IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router";

import { api, ApiProblem, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { useMe } from "../auth/session";
import { ErrorNote } from "../layout/ErrorNote";
import { ConstraintFormModal } from "../weeks/ConstraintFormModal";
import { NeededDays } from "../weeks/NeededDays";
import { PreferenceFormModal } from "../weeks/PreferenceFormModal";
import { formatWeekRange, isPastWeek, localDay, weekFrom } from "../weeks/weekDates";
import { WeekNav } from "../weeks/WeekNav";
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

export function MyWeekPage() {
  const me = useMe();
  const { which } = useParams<{ which: string }>();
  const weekStart = weekFrom(which, "next");
  const past = isPastWeek(weekStart);
  const queryClient = useQueryClient();
  const qk = ["my-week", weekStart];

  const weekQuery = useQuery({
    queryKey: qk,
    queryFn: () =>
      unwrap(
        api.GET("/me/weeks/{week_start}", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    enabled: !!me.data,
  });

  const [addConstraint, setAddConstraint] = useState(false);
  const [editConstraint, setEditConstraint] = useState<ConstraintOut | null>(null);
  const [deleteConstraint, setDeleteConstraint] = useState<ConstraintOut | null>(null);
  const [addPreference, setAddPreference] = useState(false);
  const [editPreference, setEditPreference] = useState<PreferenceOut | null>(null);
  const [deletePreference, setDeletePreference] = useState<PreferenceOut | null>(null);
  // What was typed, and for which week; until then the saved number shows.
  const [typed, setTyped] = useState<{ week: string; count: number } | null>(null);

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
      setDeletePreference(null);
    },
  });

  const desiredMutation = useMutation({
    mutationFn: (n: number) =>
      unwrap(
        api.PUT("/me/weeks/{week_start}/desired-shifts", {
          params: { path: { week_start: weekStart } },
          body: {
            count: n,
            version: weekQuery.data?.submission_version ?? null,
          },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk }),
  });

  const submitMutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/me/weeks/{week_start}/submit", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: qk }),
  });

  const week = weekQuery.data;
  const editable = !!week?.editable && !past;

  // A number a manager entered shows until the employee saves their own.
  const saved = week?.desired_shifts ?? week?.manager_desired_shifts ?? 0;
  const desired = typed?.week === weekStart ? typed.count : saved;

  const staleDesired =
    desiredMutation.error instanceof ApiProblem &&
    desiredMutation.error.code === "stale_data";
  const staleSubmit =
    submitMutation.error instanceof ApiProblem &&
    submitMutation.error.code === "stale_data";

  const deadlinePassed =
    submitMutation.error instanceof ApiProblem &&
    submitMutation.error.code === "deadline_passed";

  return (
    <Stack maw={700}>
      <Title order={2}>האילוצים שלי — {formatWeekRange(weekStart)}</Title>

      <WeekNav weekStart={weekStart} to={(segment) => `/me/weeks/${segment}`} />

      <ErrorNote error={weekQuery.error} />
      {weekQuery.isLoading && <Loader size="sm" />}

      {week && (
        <>
          {week.deadline && (
            <Alert icon={<IconInfoCircle size={16} />} color="blue" variant="light">
              מועד אחרון לשליחה: {formatDT(week.deadline)}
              {!editable && " — עבר המועד"}
            </Alert>
          )}

          {editable && <NeededDays weekStart={weekStart} queryKey={qk} />}

          {/* Constraints */}
          <Stack gap="xs">
            <Group justify="space-between">
              <Text fw={600}>אילוצים</Text>
              {editable && (
                <Button
                  size="compact-sm"
                  leftSection={<IconPlus size={14} />}
                  onClick={() => setAddConstraint(true)}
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
                    </Stack>
                    {editable && !c.set_by_manager && (
                      <Group gap={4} wrap="nowrap">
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
                    )}
                  </Group>
                </Card>
              ))
            )}
          </Stack>

          {/* Preferences */}
          <Stack gap="xs">
            <Group justify="space-between">
              <Text fw={600}>ימים מועדפים</Text>
              {editable && (
                <Button
                  size="compact-sm"
                  leftSection={<IconPlus size={14} />}
                  onClick={() => setAddPreference(true)}
                >
                  הוסף יום
                </Button>
              )}
            </Group>

            {week.preferences.length === 0 ? (
              <Text size="sm" c="dimmed">
                אין ימים מועדפים
              </Text>
            ) : (
              <Group gap="xs">
                {week.preferences.map((p) => (
                  <Badge
                    key={p.id}
                    variant="light"
                    size="lg"
                    rightSection={
                      editable && !p.set_by_manager ? (
                        <ActionIcon
                          size="xs"
                          variant="transparent"
                          color="gray"
                          aria-label="מחק העדפה"
                          onClick={() => setDeletePreference(p)}
                        >
                          ×
                        </ActionIcon>
                      ) : undefined
                    }
                  >
                    {dayName(p.day)}{p.note ? ` — ${p.note}` : ""}
                  </Badge>
                ))}
              </Group>
            )}
          </Stack>

          {/* Desired shifts */}
          {week.general_manager ? (
            <Text size="sm" c="dimmed">
              {MANAGER_SHIFTS_NOTE}
            </Text>
          ) : (
            <Stack gap="xs">
              <Text fw={600}>מספר משמרות רצוי</Text>
              <Group>
                <NumberInput
                  min={0}
                  max={7}
                  style={{ width: 100 }}
                  disabled={!editable}
                  value={desired}
                  onChange={(v) => setTyped({ week: weekStart, count: Number(v) })}
                />
                {editable && (
                  <Button
                    size="sm"
                    loading={desiredMutation.isPending}
                    onClick={() => desiredMutation.mutate(desired)}
                  >
                    שמור
                  </Button>
                )}
              </Group>
              {staleDesired && (
                <Alert color="orange" variant="light">
                  הנתונים השתנו. רעננו ונסו שוב.
                </Alert>
              )}
              {!staleDesired && <ErrorNote error={desiredMutation.error} />}
            </Stack>
          )}

          {/* Submit */}
          {editable && (
            <Stack gap="xs">
              <Button
                size="md"
                color={week.submitted ? "gray" : "blue"}
                loading={submitMutation.isPending}
                onClick={() => submitMutation.mutate()}
              >
                {week.submitted ? "שלח שוב" : "שלח לרכזת"}
              </Button>
              {staleSubmit && (
                <Alert color="orange" variant="light">
                  הנתונים השתנו. רעננו ונסו שוב.
                </Alert>
              )}
              {deadlinePassed && (
                <Alert color="red" variant="light">
                  המועד האחרון עבר. לא ניתן לשלוח.
                </Alert>
              )}
              {!staleSubmit && !deadlinePassed && (
                <ErrorNote error={submitMutation.error} />
              )}
            </Stack>
          )}

          {week.submitted && !editable && (
            <Badge color="green" variant="light" size="lg">
              השבוע נשלח ✓
            </Badge>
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
        opened={addConstraint || editConstraint !== null}
        onClose={() => {
          setAddConstraint(false);
          setEditConstraint(null);
        }}
        constraint={editConstraint ?? undefined}
        queryKey={qk}
      />

      <PreferenceFormModal
        key={`preference-${editPreference?.id ?? "new"}`}
        opened={addPreference || editPreference !== null}
        onClose={() => {
          setAddPreference(false);
          setEditPreference(null);
        }}
        preference={editPreference ?? undefined}
        queryKey={qk}
      />

      {/* Delete constraint confirm */}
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
              onClick={() =>
                deleteConstraint && deleteConstraintMutation.mutate(deleteConstraint)
              }
            >
              מחק
            </Button>
          </Group>
        </Stack>
      </Modal>

      {/* Delete preference confirm */}
      <Modal
        opened={deletePreference !== null}
        onClose={() => setDeletePreference(null)}
        title="מחיקת העדפה"
      >
        <Stack>
          <Text size="sm">האם להסיר את {deletePreference ? dayName(deletePreference.day) : ""} מהעדפות?</Text>
          <ErrorNote error={deletePreferenceMutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeletePreference(null)}>
              ביטול
            </Button>
            <Button
              color="red"
              loading={deletePreferenceMutation.isPending}
              onClick={() =>
                deletePreference && deletePreferenceMutation.mutate(deletePreference)
              }
            >
              הסר
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
