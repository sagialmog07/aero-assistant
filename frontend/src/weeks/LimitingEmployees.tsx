import { Anchor, Loader, Stack, Table, Text, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { api, unwrap } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { weekSegment } from "./weekDates";

/** The few people whose constraints block the most positions: where the week is tight. */
export function LimitingEmployees({ weekStart }: { weekStart: string }) {
  const query = useQuery({
    queryKey: ["limiting-employees", weekStart],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/limiting-employees", {
          params: { path: { week_start: weekStart } },
        }),
      ),
  });

  return (
    <Stack gap="xs">
      <Title order={3} size="h4">
        מי מגביל את האיוש
      </Title>
      <ErrorNote error={query.error} />
      {query.isLoading && <Loader size="sm" />}
      {query.data?.length === 0 && (
        <Text size="sm" c="dimmed">
          אין אילוצים שחוסמים עמדות במשמרות השבוע
        </Text>
      )}
      {!!query.data?.length && (
        <Table withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>עובד</Table.Th>
              <Table.Th>עמדות חסומות</Table.Th>
              <Table.Th>ימים פנויים (חול/סוף שבוע)</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {query.data.map((row) => (
              <Table.Tr key={row.employee_id}>
                <Table.Td>
                  <Anchor
                    component={Link}
                    to={`/weeks/${weekSegment(weekStart)}/constraints/${row.employee_id}`}
                  >
                    {row.first_name} {row.last_name}
                  </Anchor>
                </Table.Td>
                <Table.Td>{row.blocked_positions}</Table.Td>
                <Table.Td>
                  {row.open_days.weekdays} / {row.open_days.weekend}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
    </Stack>
  );
}
