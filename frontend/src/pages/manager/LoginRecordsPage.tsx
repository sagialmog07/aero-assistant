import { Badge, Button, Card, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { IconLogin } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { isManager, useMe } from "../../auth/session";
import { ErrorNote } from "../../layout/ErrorNote";

type LoginRecord = components["schemas"]["LoginRecordEntry"];
type Outcome = LoginRecord["outcome"];

// One label and colour for every outcome in app/services/login_records.py.
const OUTCOME: Record<Outcome, { label: string; color: string }> = {
  success: { label: "כניסה", color: "green" },
  wrong_password: { label: "סיסמה שגויה", color: "red" },
  unknown_user: { label: "שם משתמש לא קיים", color: "red" },
  pending: { label: "ממתין לאישור", color: "yellow" },
  blocked: { label: "חשבון חסום", color: "red" },
  deactivated: { label: "משתמש מושבת", color: "red" },
};

function formatAt(iso: string) {
  return new Date(iso).toLocaleString("he-IL", {
    timeZone: "Asia/Jerusalem",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function LoginRecordsPage() {
  const { data: me } = useMe();
  const [olderThan, setOlderThan] = useState<number | undefined>(undefined);
  const [entries, setEntries] = useState<LoginRecord[]>([]);
  const [nextId, setNextId] = useState<number | null | undefined>(undefined);

  const query = useQuery({
    queryKey: ["login-records", olderThan],
    queryFn: async () => {
      const data = await unwrap(
        api.GET("/login-records", {
          params: { query: { limit: 50, older_than_id: olderThan } },
        }),
      );
      setEntries((prev) => (olderThan === undefined ? data.entries : [...prev, ...data.entries]));
      setNextId(data.next_older_than_id);
      return data;
    },
    enabled: !!me,
  });

  if (me && !isManager(me)) return <Navigate to="/" replace />;

  return (
    <Stack maw={800}>
      <Group gap="xs">
        <IconLogin aria-hidden size={24} color="var(--mantine-color-orange-6)" />
        <Title order={2}>כניסות למערכת</Title>
      </Group>
      <Text size="sm" c="dimmed">
        כל ניסיון כניסה שהגיע לבדיקת הסיסמה, נשמר שנתיים. ניסיונות שנחסמו בגלל נעילה לא נרשמים.
      </Text>

      <ErrorNote error={query.error} />
      {query.isLoading && <Loader size="sm" />}

      {entries.length === 0 && !query.isLoading && (
        <Text size="sm" c="dimmed">אין רשומות</Text>
      )}

      <Stack gap="xs">
        {entries.map((entry) => (
          <Card key={entry.id} withBorder p="sm">
            <Group gap="xs">
              <Badge size="xs" variant="light" color={OUTCOME[entry.outcome].color}>
                {OUTCOME[entry.outcome].label}
              </Badge>
              {entry.username && (
                <Text size="sm" fw={500} dir="ltr">
                  {entry.username}
                </Text>
              )}
            </Group>
            <Text size="xs" c="dimmed">{formatAt(entry.at)}</Text>
            {entry.user_agent && (
              <Text size="xs" c="dimmed" dir="ltr" style={{ wordBreak: "break-all" }}>
                {entry.user_agent}
              </Text>
            )}
          </Card>
        ))}
      </Stack>

      {nextId != null && (
        <Button variant="default" loading={query.isFetching} onClick={() => setOlderThan(nextId)}>
          טען עוד
        </Button>
      )}
    </Stack>
  );
}
