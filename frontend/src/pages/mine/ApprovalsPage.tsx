/**
 * What the user's agents asked to do (D22). Nothing happens until approved here. The words
 * come from the server, built from its own data; the agent's name is its own claim, so it is
 * shown with its address.
 */
import { Button, Card, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { IconChecklist } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Navigate } from "react-router";

import { api, unwrap } from "../../api/client";
import { useMe } from "../../auth/session";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";
import { formatDateTime } from "../../lib/dates";

type Action = components["schemas"]["WaitingAction"];

const WAITING = ["agent-actions"] as const;

export function ApprovalsPage() {
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const waiting = useQuery({
    queryKey: WAITING,
    queryFn: () => unwrap(api.GET("/agent-actions")),
    // With agents switched off the request does not exist.
    enabled: me?.agents_enabled !== false,
  });
  const answer = useMutation({
    mutationFn: ({ action, approve }: { action: Action; approve: boolean }) => {
      const params = { path: { action_id: action.id } };
      return approve
        ? unwrap(
            api.POST("/agent-actions/{action_id}/approve", {
              params,
              // What was on the screen: the server refuses if it is no longer so.
              body: { fingerprint: action.fingerprint ?? "" },
            }),
          )
        : unwrap(api.POST("/agent-actions/{action_id}/reject", { params }));
    },
    // An approved action changes what other screens show.
    onSettled: () => queryClient.invalidateQueries(),
  });

  if (me && !me.agents_enabled) return <Navigate to="/" replace />;

  return (
    <Stack maw={700}>
      <Group gap="xs">
        <IconChecklist aria-hidden size={24} color="var(--mantine-color-orange-6)" />
        <Title order={2}>אישורים לסוכן</Title>
      </Group>
      <Text size="sm" c="dimmed">
        פעולות שסוכן מחובר ביקש לבצע בשמכם. שום דבר לא קורה בלי אישור שלכם כאן.
      </Text>
      <ErrorNote error={waiting.error ?? answer.error} />
      {waiting.isLoading && <Loader size="sm" />}
      {waiting.data?.length === 0 && <Text size="sm">אין פעולות שמחכות לאישור.</Text>}
      {waiting.data?.map((action) => (
        <Card key={action.id} withBorder p="sm">
          <Stack gap={4}>
            <Text fw={700}>{action.title ?? "אין לכם יותר הרשאה לפעולה הזו"}</Text>
            {action.lines.map((line) => (
              <Text key={line} size="sm">
                {line}
              </Text>
            ))}
            <Text size="xs" c="dimmed">
              ביקש: <b dir="auto">{action.agent}</b> (<span dir="ltr">{action.address}</span>)
            </Text>
            <Text size="xs" c="dimmed">
              {formatDateTime(action.requested_at)} · בתוקף עד {formatDateTime(action.expires_at)}
            </Text>
            <Group mt="xs">
              {action.fingerprint && (
                <Button
                  size="compact-md"
                  disabled={answer.isPending}
                  onClick={() => answer.mutate({ action, approve: true })}
                >
                  אישור
                </Button>
              )}
              <Button
                size="compact-md"
                variant="default"
                disabled={answer.isPending}
                onClick={() => answer.mutate({ action, approve: false })}
              >
                דחייה
              </Button>
            </Group>
          </Stack>
        </Card>
      ))}
    </Stack>
  );
}
