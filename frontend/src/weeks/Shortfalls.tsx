import { Alert, Badge, Card, Checkbox, Group, Stack, Text, Title } from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { shortfallsKey, useShortfalls } from "./shortfallQuery";

type Shortfall = components["schemas"]["ShortfallOut"];

function reasonText(entry: Shortfall): string {
  switch (entry.reason) {
    case "asked_for_fewer":
      return `המספר המבוקש לשבוע נמוך מהחוזה: ${entry.asked}`;
    case "not_available":
      return "אין מספיק זמינות (אילוצים והיעדרויות)";
    case "position_free":
      return "יש עמדה פנויה שמתאימה: אפשר לשבץ";
    case "no_position_left":
      return "לא נשארה עמדה מתאימה";
  }
}

/** Everyone below their contract. The week cannot be published until each one is ticked. */
export function ShortfallPanel({ weekStart }: { weekStart: string }) {
  const queryClient = useQueryClient();
  const query = useShortfalls(weekStart, true);

  const tick = useMutation({
    mutationFn: ({ entry, approved }: { entry: Shortfall; approved: boolean }) => {
      const params = {
        path: { week_start: weekStart, employee_id: entry.person.employee_id },
      };
      return unwrap(
        approved
          ? api.PUT("/weeks/{week_start}/shortfalls/{employee_id}/approval", {
              params,
              // What was shown: if it changed meanwhile, the server refuses the tick.
              body: { contract: entry.contract, assignment_ids: entry.assignment_ids },
            })
          : api.DELETE("/weeks/{week_start}/shortfalls/{employee_id}/approval", { params }),
      );
    },
    // Also after a refusal, to show how things are now. Returned, so that the boxes stay
    // disabled until the new list is here.
    onSettled: () => queryClient.invalidateQueries({ queryKey: shortfallsKey(weekStart) }),
  });

  if (query.error) return <ErrorNote error={query.error} />;
  const people = query.data?.people ?? [];
  if (people.length === 0) return null;
  const ticked = people.filter((entry) => entry.approval).length;

  return (
    <Card withBorder p="sm" mt="lg">
      <Stack gap="sm">
        <Group justify="space-between">
          <Title order={3} size="h5">
            מתחת לחוזה
          </Title>
          <Badge color={ticked === people.length ? "green" : "orange"}>
            אושרו {ticked}/{people.length}
          </Badge>
        </Group>
        <Alert variant="light" color="gray">
          אפשר לפרסם רק אחרי שמסמנים כל אחד: ראיתי ואישרתי. שינוי במשמרות של עובד מבטל את
          הסימון שלו.
        </Alert>
        <ErrorNote error={tick.error} />
        {people.map((entry) => (
          <Checkbox
            key={entry.person.employee_id}
            checked={entry.approval !== null}
            disabled={tick.isPending}
            onChange={(event) => tick.mutate({ entry, approved: event.currentTarget.checked })}
            label={`${entry.person.first_name} ${entry.person.last_name}: ${entry.held} מתוך ${entry.contract} משמרות בחוזה`}
            description={
              <>
                <Text span inherit>
                  {reasonText(entry)}
                </Text>
                {entry.approval && (
                  <Text span inherit>
                    {" · "}אושר על ידי {entry.approval.approved_by.first_name}{" "}
                    {entry.approval.approved_by.last_name}
                  </Text>
                )}
              </>
            }
          />
        ))}
      </Stack>
    </Card>
  );
}
