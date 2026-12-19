import { Anchor, Loader, Table, Text } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { api, unwrap } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { TableCard } from "../layout/TableCard";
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
    <TableCard
      title="מי מגביל את האיוש"
      description="העובדים שהאילוצים שלהם חוסמים הכי הרבה עמדות השבוע: כדאי לפנות אליהם קודם ולבקש לפנות יום."
    >
      <ErrorNote error={query.error} />
      {query.isLoading && <Loader size="sm" />}
      {query.data?.length === 0 && (
        <Text size="sm" c="dimmed">
          אין אילוצים שחוסמים עמדות במשמרות השבוע
        </Text>
      )}
      {!!query.data?.length && (
        <Table highlightOnHover withTableBorder striped>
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
                    viewTransition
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
    </TableCard>
  );
}
