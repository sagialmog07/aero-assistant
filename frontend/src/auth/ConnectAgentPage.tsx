/**
 * The approval screen an agent sends its user to (D22). Nothing is connected until a button
 * here is pressed. The agent's name is its own claim, so the address the answer goes to,
 * which cannot be faked, is shown with it.
 */
import { Button, Group, Loader, Stack, Text } from "@mantine/core";
import { IconPlugConnected } from "@tabler/icons-react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";

import { api, unwrap } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { leaveFor } from "../lib/leave";
import { AuthCard } from "./AuthCard";
import { useMe } from "./session";

export function ConnectAgentPage() {
  const [search] = useSearchParams();
  const request = search.get("request") ?? "";
  const me = useMe();
  const asking = useQuery({
    queryKey: ["agent-request", request],
    queryFn: () => unwrap(api.POST("/agents/requests/read", { body: { request } })),
    retry: false,
  });
  const answer = useMutation({
    mutationFn: (approve: boolean) =>
      unwrap(
        api.POST(approve ? "/agents/requests/approve" : "/agents/requests/deny", {
          body: { request },
        }),
      ),
    onSuccess: (reply) => leaveFor(reply.redirect_to),
  });
  // After an answer the page is on its way out: no second press.
  const answered = answer.isPending || answer.isSuccess;

  return (
    <AuthCard title="חיבור סוכן" icon={<IconPlugConnected size={24} />}>
      {asking.isPending && <Loader aria-label="טוען" />}
      <ErrorNote error={asking.error ?? answer.error} />
      {asking.data && (
        <Stack>
          <Text>
            <b dir="auto">{asking.data.name}</b> מבקש לפעול בשמכם
            {me.data && ` (${me.data.first_name} ${me.data.last_name})`}.
          </Text>
          <Text size="sm">
            התשובה תישלח אל: <b dir="ltr">{asking.data.address}</b>
          </Text>
          <Text size="sm">
            הסוכן יפעל לפי ההרשאות שלכם. כרגע הוא יכול רק לקרוא את המשמרות שלכם. בהמשך יתווספו
            פעולות, ופרסום, מחיקה והרשאות יחכו לאישור שלכם בתוך האפליקציה.
          </Text>
          <Text size="sm" c="dimmed">
            מה שהסוכן קורא עובר לחברה שמפעילה אותו. אשרו רק אם התחלתם את החיבור בעצמכם עכשיו.
            אפשר לנתק בכל רגע במסך הפרופיל.
          </Text>
          <Group grow>
            <Button disabled={answered} onClick={() => answer.mutate(true)}>
              אישור
            </Button>
            <Button variant="default" disabled={answered} onClick={() => answer.mutate(false)}>
              ביטול
            </Button>
          </Group>
        </Stack>
      )}
    </AuthCard>
  );
}
