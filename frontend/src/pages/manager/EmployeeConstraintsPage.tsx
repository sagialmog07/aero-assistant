import { Badge, Button, Group, Loader, NumberInput, Stack, Text, Title } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate, useParams } from "react-router";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { useMe } from "../../auth/session";
import { ErrorNote } from "../../layout/ErrorNote";
import { AbsenceList } from "../../weeks/AbsenceList";
import { ConstraintList } from "../../weeks/ConstraintList";
import { formatMoment } from "../../weeks/entryText";
import { PreferenceBadges } from "../../weeks/PreferenceBadges";
import { formatWeekRange, isPastWeek, weekFrom } from "../../weeks/weekDates";
import { MANAGER_SHIFTS_NOTE } from "../shared/managerShifts";

type PreferenceOut = components["schemas"]["PreferenceOut"];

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

  // The week's list of employees has the name; this page's own answer has only the number.
  const statusQuery = useQuery({
    queryKey: ["week-status", weekStart],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/status", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    enabled: !!me.data,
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
  // What was typed, and for which week and employee; until then the saved number shows.
  const [typed, setTyped] = useState<{ key: string; count: number } | null>(null);
  const typedKey = `${weekStart}/${empId}`;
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
  const employee = statusQuery.data?.employees.find((e) => e.employee_id === empId);
  const saved = week?.manager_desired_shifts ?? week?.desired_shifts ?? 0;
  const desired = typed?.key === typedKey ? typed.count : saved;

  return (
    <Stack maw={700}>
      <Title order={2}>
        {formatWeekRange(weekStart)}
        {employee && (
          <Text span size="lg" fw={400} c="dimmed" ms="xs">
            — {employee.first_name} {employee.last_name}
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
                מועד אחרון: {formatMoment(week.deadline)}
              </Text>
            )}
          </Group>

          <ConstraintList
            constraints={week.constraints}
            canAdd={!past}
            canChange={() => !past}
            showReplaced
            employeeId={empId}
            queryKey={qk}
          />

          {/* Preferences */}
          <Stack gap="xs">
            <Text fw={600}>ימים מועדפים</Text>
            {week.preferences.length === 0 ? (
              <Text size="sm" c="dimmed">
                אין העדפות
              </Text>
            ) : (
              <PreferenceBadges
                preferences={week.preferences}
                canRemove={() => !past}
                onRemove={(p) => deletePreferenceMutation.mutate(p)}
              />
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
                  value={desired}
                  onChange={(v) => setTyped({ key: typedKey, count: Number(v) })}
                />
                <Button
                  size="sm"
                  disabled={past}
                  loading={desiredMutation.isPending}
                  onClick={() => desiredMutation.mutate(desired)}
                >
                  קבע
                </Button>
              </Group>
              <ErrorNote error={desiredMutation.error} />
            </Stack>
          )}

          <AbsenceList absences={week.absences} />
        </>
      )}

    </Stack>
  );
}
