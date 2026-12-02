import { Button, Text } from "@mantine/core";
import { IconBellRinging } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { currentSubscription, pushSupported, turnOff, turnOn } from "./push";

const STATE = ["push", "subscribed"] as const;

/** "Allow notifications on this phone". Shown only where the server and browser can. */
export function PushSwitch() {
  const supported = pushSupported();
  const queryClient = useQueryClient();
  const config = useQuery({
    queryKey: ["push", "config"],
    queryFn: () => unwrap(api.GET("/me/push")),
    enabled: supported,
  });
  const key = config.data?.public_key;
  const subscribed = useQuery({
    queryKey: STATE,
    queryFn: async () => (await currentSubscription()) !== null,
    enabled: !!key,
  });
  const change = useMutation({
    mutationFn: async (on: boolean) => (on ? turnOn(key!) : turnOff()),
    onSettled: () => queryClient.invalidateQueries({ queryKey: STATE }),
  });

  if (!supported || !key || subscribed.data === undefined) return null;
  return (
    <>
      <Button
        w="fit-content"
        variant={subscribed.data ? "default" : "light"}
        leftSection={<IconBellRinging size={16} />}
        loading={change.isPending}
        onClick={() => change.mutate(!subscribed.data)}
      >
        {subscribed.data ? "כיבוי התראות במכשיר הזה" : "קבלת התראות במכשיר הזה"}
      </Button>
      {change.data === "denied" && (
        <Text size="sm" c="red">
          הדפדפן חוסם התראות לאתר הזה. אפשר לאשר אותן בהגדרות הדפדפן.
        </Text>
      )}
      <ErrorNote error={change.error} />
    </>
  );
}
