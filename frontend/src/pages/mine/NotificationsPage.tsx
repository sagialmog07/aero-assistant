import { Badge, Button, Card, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { IconBell } from "@tabler/icons-react";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link } from "react-router";

import { api, unwrap } from "../../api/client";
import { formatDateTime } from "../../lib/dates";
import { ErrorNote } from "../../layout/ErrorNote";
import { describe } from "../../notifications/describe";
import { INBOX, UNREAD } from "../../notifications/keys";
import { PushSwitch } from "../../notifications/PushSwitch";

/** The person's messages, newest first. Opening the screen marks them read. */
export function NotificationsPage() {
  const queryClient = useQueryClient();
  const inbox = useInfiniteQuery({
    queryKey: INBOX,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET("/me/notifications", { params: { query: { older_than_id: pageParam } } })),
    initialPageParam: undefined as number | undefined,
    getNextPageParam: (page) => page.next_older_than_id ?? undefined,
    // What was new stays marked as new until the screen is opened again.
    refetchOnWindowFocus: false,
    gcTime: 0,
  });
  const { mutate: markRead } = useMutation({
    mutationFn: (upToId: number) =>
      unwrap(api.POST("/me/notifications/read", { body: { up_to_id: upToId } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: UNREAD }),
  });
  const first = inbox.data?.pages[0];
  const newest = first && first.unread > 0 ? first.notifications[0]?.id : undefined;
  useEffect(() => {
    if (newest !== undefined) markRead(newest);
  }, [newest, markRead]);
  const found = inbox.data?.pages.flatMap((page) => page.notifications) ?? [];

  return (
    <Stack maw={700}>
      <Group gap="xs">
        <IconBell aria-hidden size={24} color="var(--mantine-color-orange-6)" />
        <Title order={2}>הודעות</Title>
      </Group>
      <PushSwitch />
      <ErrorNote error={inbox.error} />
      {inbox.isLoading && <Loader size="sm" />}
      {inbox.isSuccess && found.length === 0 && (
        <Text size="sm" c="dimmed">
          אין הודעות
        </Text>
      )}
      {found.map((message) => {
        const shown = describe(message.kind, message.params);
        return (
          <Card key={message.id} withBorder p="sm">
            <Group justify="space-between" wrap="nowrap" align="flex-start">
              <div>
                <Text size="sm" fw={message.read ? 400 : 700}>
                  {shown.text}
                </Text>
                <Text size="xs" c="dimmed">
                  {formatDateTime(message.created_at)}
                </Text>
              </div>
              {!message.read && (
                <Badge size="sm" color="red" variant="light">
                  חדש
                </Badge>
              )}
            </Group>
            {shown.to && (
              <Button component={Link} viewTransition to={shown.to} size="compact-sm" variant="subtle" mt={4}>
                למעבר
              </Button>
            )}
          </Card>
        );
      })}
      {inbox.hasNextPage && (
        <Button
          variant="default"
          w="fit-content"
          loading={inbox.isFetchingNextPage}
          onClick={() => inbox.fetchNextPage()}
        >
          הודעות קודמות
        </Button>
      )}
    </Stack>
  );
}
