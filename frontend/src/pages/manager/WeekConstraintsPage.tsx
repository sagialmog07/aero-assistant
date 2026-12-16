import {
  Badge,
  Button,
  Group,
  Loader,
  Stack,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { DateTimePicker } from "@mantine/dates";
import { IconListCheck } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router";

import { api, unwrap } from "../../api/client";
import { useMe } from "../../auth/session";
import { ErrorNote } from "../../layout/ErrorNote";
import { TableCard } from "../../layout/TableCard";
import { LimitingEmployees } from "../../weeks/LimitingEmployees";
import { formatWeekRange, isPastWeek, weekFrom, weekSegment } from "../../weeks/weekDates";
import { WeekNav } from "../../weeks/WeekNav";

export function WeekConstraintsPage() {
  const me = useMe();
  const { which } = useParams<{ which: string }>();
  const weekStart = weekFrom(which, "current");
  const past = isPastWeek(weekStart);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [deadlineValue, setDeadlineValue] = useState<Date | null>(null);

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

  const deadlineMutation = useMutation({
    mutationFn: (dt: Date) =>
      unwrap(
        api.PUT("/weeks/{week_start}/deadline", {
          params: { path: { week_start: weekStart } },
          body: {
            edit_deadline: dt.toISOString(),
            version: statusQuery.data?.deadline_version ?? null,
          },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["week-status", weekStart] }),
  });

  if (me.data && me.data.permission_role !== "manager") {
    return <Navigate to="/" replace />;
  }

  const status = statusQuery.data;

  return (
    <Stack maw={800}>
      <Group gap="xs">
        <IconListCheck aria-hidden size={24} color="var(--mantine-color-orange-6)" />
        <Title order={2}>אילוצי עובדים — {formatWeekRange(weekStart)}</Title>
      </Group>

      <WeekNav weekStart={weekStart} to={(segment) => `/weeks/${segment}/constraints`} />

      <ErrorNote error={statusQuery.error} />
      {statusQuery.isLoading && <Loader size="sm" />}

      {status && (
        <>
          <Text size="sm" c="dimmed">
            שלחו {status.submitted_count}/{status.expected_count} עובדים
          </Text>

          {/* Deadline setter */}
          {!past && (
            <Group align="flex-end" wrap="nowrap">
              <DateTimePicker
                label="מועד אחרון לשליחה"
                valueFormat="DD/MM/YYYY HH:mm"
                value={
                  deadlineValue ??
                  (status.deadline ? new Date(status.deadline) : null)
                }
                onChange={(v) => setDeadlineValue(v ? new Date(v) : null)}
                style={{ flex: 1 }}
              />
              <Button
                loading={deadlineMutation.isPending}
                onClick={() =>
                  (deadlineValue ?? (status.deadline ? new Date(status.deadline) : null)) &&
                  deadlineMutation.mutate(
                    deadlineValue ?? new Date(status.deadline!),
                  )
                }
              >
                קבע מועד
              </Button>
            </Group>
          )}
          <ErrorNote error={deadlineMutation.error} />

          <LimitingEmployees weekStart={weekStart} />

          <TableCard title="סטטוס הגשות" description="מי שלח את השבוע, כמה ימים פנויים נשארו לו וכמה משמרות ביקש.">
          <Table highlightOnHover withTableBorder striped>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>עובד</Table.Th>
                <Table.Th>שלח</Table.Th>
                <Table.Th>ימים פנויים (חול/סוף שבוע)</Table.Th>
                <Table.Th>משמרות רצויות</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {status.employees.map((emp) => (
                <Table.Tr
                  key={emp.employee_id}
                  style={{ cursor: "pointer" }}
                  onClick={() =>
                    navigate(
                      `/weeks/${weekSegment(weekStart)}/constraints/${emp.employee_id}`,
                      { viewTransition: true },
                    )
                  }
                >
                  <Table.Td>
                    {emp.first_name} {emp.last_name}
                  </Table.Td>
                  <Table.Td>
                    {emp.submitted ? (
                      <Badge color="green" variant="light" size="sm">
                        שלח
                      </Badge>
                    ) : (
                      <Badge color="gray" variant="light" size="sm">
                        לא שלח
                      </Badge>
                    )}
                  </Table.Td>
                  <Table.Td>
                    {emp.open_days.weekdays} / {emp.open_days.weekend}
                  </Table.Td>
                  <Table.Td>{emp.desired_shifts}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>

          {status.employees.length === 0 && (
            <Text size="sm" c="dimmed">
              אין עובדים פעילים
            </Text>
          )}
          </TableCard>
        </>
      )}
    </Stack>
  );
}
