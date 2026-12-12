/** The agents this user connected (D22), on the profile screen. */
import { Button, Card, Group, Stack, Text, Title } from "@mantine/core";
import { IconPlugConnected } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import { ErrorNote } from "../../layout/ErrorNote";
import { formatDateTime } from "../../lib/dates";

const AGENTS = ["agents"] as const;

export function ConnectedAgents() {
  const queryClient = useQueryClient();
  const agents = useQuery({ queryKey: AGENTS, queryFn: () => unwrap(api.GET("/agents")) });
  const disconnect = useMutation({
    mutationFn: (agentId: number) =>
      unwrap(
        api.POST("/agents/{agent_id}/disconnect", {
          params: { path: { agent_id: agentId } },
        }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: AGENTS }),
  });

  return (
    <Stack gap="xs">
      <Group gap="xs">
        <IconPlugConnected aria-hidden size={20} color="var(--mantine-color-orange-6)" />
        <Title order={3}>סוכנים מחוברים</Title>
      </Group>
      <Text size="sm" c="dimmed">
        סוכן מחובר פועל בשמכם. לא מזהים אחד מהם? נתקו אותו.
      </Text>
      <ErrorNote error={agents.error ?? disconnect.error} />
      {agents.data?.length === 0 && <Text size="sm">אין סוכנים מחוברים.</Text>}
      {agents.data?.map((agent) => (
        <Card key={agent.id} withBorder padding="sm">
          <Group justify="space-between" wrap="nowrap">
            <div>
              <Text fw={500} dir="auto">
                {agent.name}
              </Text>
              <Text size="sm" c="dimmed">
                <span dir="ltr">{agent.address}</span>
              </Text>
              <Text size="sm" c="dimmed">
                חובר: {formatDateTime(agent.connected_at)}
              </Text>
              <Text size="sm" c="dimmed">
                שימוש אחרון:{" "}
                {agent.last_used_at ? formatDateTime(agent.last_used_at) : "עוד לא היה"}
              </Text>
            </div>
            <Button
              size="compact-sm"
              variant="light"
              color="red"
              aria-label={`ניתוק ${agent.name}`}
              loading={disconnect.isPending && disconnect.variables === agent.id}
              onClick={() => disconnect.mutate(agent.id)}
            >
              ניתוק
            </Button>
          </Group>
        </Card>
      ))}
    </Stack>
  );
}
