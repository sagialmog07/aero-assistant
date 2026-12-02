import {
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { IconHistory } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { isManager, useMe } from "../auth/session";
import { ErrorNote } from "../layout/ErrorNote";

type LogEntry = components["schemas"]["LogEntry"];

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

const ACTION_LABEL: Record<string, string> = {
  approve_signup: "אישור הרשמה",
  reject_signup: "דחיית הרשמה",
  block_user: "חסימת משתמש",
  unblock_user: "ביטול חסימה",
  deactivate_user: "ביטול פעילות",
  reactivate_user: "הפעלה מחדש",
  reset_password: "איפוס סיסמה",
  update_profile: "עדכון פרופיל",
  approve_absence: "אישור היעדרות",
  reject_absence: "דחיית היעדרות",
  approve_km: "אישור ק\"מ",
  reject_km: "דחיית ק\"מ",
  change_permission: "שינוי הרשאה",
};

function entryColor(action: string) {
  if (action.startsWith("reject") || action.includes("block") || action.includes("deactivate"))
    return "red";
  if (action.startsWith("approve") || action.includes("unblock") || action.includes("reactivate"))
    return "green";
  return "blue";
}

function LogEntryCard({ entry }: { entry: LogEntry }) {
  const [expanded, setExpanded] = useState(false);
  const label = ACTION_LABEL[entry.action] ?? entry.action;
  const color = entryColor(entry.action);

  return (
    <Card withBorder p="sm">
      <Group justify="space-between" wrap="nowrap">
        <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
          <Group gap="xs">
            <Badge size="xs" color={color} variant="light">{label}</Badge>
            {entry.subject_name && (
              <Text size="sm" fw={500}>{entry.subject_name}</Text>
            )}
          </Group>
          <Text size="xs" c="dimmed">
            {entry.actor_name ?? "מערכת"} · {formatAt(entry.at)}
          </Text>
        </Stack>
        {(entry.before || entry.after) && (
          <Button
            size="compact-xs"
            variant="subtle"
            onClick={() => setExpanded((x) => !x)}
          >
            {expanded ? "הסתר" : "פרטים"}
          </Button>
        )}
      </Group>
      {expanded && (
        <Stack gap={4} mt="xs">
          {entry.before && (
            <Text size="xs" c="dimmed" style={{ fontFamily: "monospace", whiteSpace: "pre-wrap", wordBreak: "break-all" }}>
              לפני: {JSON.stringify(entry.before, null, 2)}
            </Text>
          )}
          {entry.after && (
            <Text size="xs" c="dimmed" style={{ fontFamily: "monospace", whiteSpace: "pre-wrap", wordBreak: "break-all" }}>
              אחרי: {JSON.stringify(entry.after, null, 2)}
            </Text>
          )}
        </Stack>
      )}
    </Card>
  );
}

export function AuditLogPage() {
  const { data: me } = useMe();
  const [olderThan, setOlderThan] = useState<number | undefined>(undefined);
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const [nextId, setNextId] = useState<number | null | undefined>(undefined);

  const query = useQuery({
    queryKey: ["audit-log", olderThan],
    queryFn: async () => {
      const data = await unwrap(
        api.GET("/audit-log", {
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
        <IconHistory aria-hidden size={24} color="var(--mantine-color-orange-6)" />
        <Title order={2}>יומן פעולות</Title>
      </Group>

      <ErrorNote error={query.error} />
      {query.isLoading && <Loader size="sm" />}

      {entries.length === 0 && !query.isLoading && (
        <Text size="sm" c="dimmed">אין רשומות</Text>
      )}

      <Stack gap="xs">
        {entries.map((e) => (
          <LogEntryCard key={e.id} entry={e} />
        ))}
      </Stack>

      {nextId != null && (
        <Button
          variant="default"
          loading={query.isFetching}
          onClick={() => setOlderThan(nextId)}
        >
          טען עוד
        </Button>
      )}
    </Stack>
  );
}
