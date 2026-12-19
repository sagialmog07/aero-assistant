import { ActionIcon, Indicator } from "@mantine/core";
import { IconBell } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { api, unwrap } from "../api/client";
import { UNREAD } from "./keys";

/**
 * The header's bell with the number of unread messages. It asks when a screen opens or the
 * app comes back to the front, and never on a timer, so an idle database can sleep (D12).
 */
export function NotificationBell() {
  const unread = useQuery({
    queryKey: UNREAD,
    queryFn: () => unwrap(api.GET("/me/notifications", { params: { query: { limit: 1 } } })),
    staleTime: 60_000,
  });
  const count = unread.data?.unread ?? 0;
  return (
    <Indicator label={count > 99 ? "99+" : count} size={16} disabled={count === 0} color="red">
      <ActionIcon
        component={Link}
        viewTransition
        to="/notifications"
        variant="subtle"
        aria-label={count === 0 ? "הודעות" : `הודעות, ${count} חדשות`}
      >
        <IconBell size={20} />
      </ActionIcon>
    </Indicator>
  );
}
