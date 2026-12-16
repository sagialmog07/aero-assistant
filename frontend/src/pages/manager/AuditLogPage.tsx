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

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { isManager, useMe } from "../../auth/session";
import { ErrorNote } from "../../layout/ErrorNote";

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

// One label for every action in app/services/audit.py; tests/test_error_messages.py checks it.
const ACTION_LABEL: Record<string, string> = {
  signup_approved: "אישור הרשמה",
  signup_rejected: "דחיית הרשמה",
  first_manager_created: "יצירת המנהל הראשון",
  password_reset: "איפוס סיסמה",
  user_blocked: "חסימת משתמש",
  user_unblocked: "שחרור חסימה",
  user_deactivated: "השבתת משתמש",
  user_reactivated: "החזרת משתמש לפעילות",
  login_unlocked: "שחרור כניסה נעולה",
  signup_places_opened: "פתיחת מקומות הרשמה",
  km_approved: 'אישור ק"מ',
  km_rejected: 'דחיית ק"מ',
  absence_approved: "אישור היעדרות",
  absence_rejected: "דחיית היעדרות",
  absence_cancelled: "ביטול היעדרות",
  deadline_set: "שינוי מועד אחרון",
  shift_cancelled: "ביטול משמרת",
  shift_hidden: "הוסרה מהשבועית",
  shift_draft_confirmed: "הוספת משמרת טיוטה לתכנון השבועי",
  shift_draft_removed: "הסרת משמרת טיוטה",
  swap_approved: "אישור חילוף",
  short_break_approved: "אישור מנוחה קצרה",
  permission_changed: "שינוי הרשאה",
  certifications_changed: "שינוי הסמכות",
  vehicle_retired: "הוצאת רכב משימוש",
  vehicle_restored: "החזרת רכב לשימוש",
  site_created: "הוספת אתר",
  site_changed: "שינוי אתר",
  site_retired: "הוצאת אתר משימוש",
  site_restored: "החזרת אתר לשימוש",
  tool_created: "הוספת כלי",
  tool_changed: "שינוי כלי",
  tool_retired: "הוצאת כלי משימוש",
  tool_restored: "החזרת כלי לשימוש",
  office_duty_created: "הוספת דרישת משרד",
  office_duty_changed: "שינוי דרישת משרד",
  office_duty_deleted: "מחיקת דרישת משרד",
  office_assigned: "שיבוץ למשרד",
  office_removed: "הורדה מעבודת משרד",
  aircraft_created: "הוספת מטוס",
  aircraft_changed: "שינוי מטוס",
  aircraft_retired: "הוצאת מטוס משימוש",
  aircraft_restored: "החזרת מטוס לשימוש",
  aircraft_serviceable: "שינוי מצב שמישות של מטוס",
  schedule_run: "הרצת שיבוץ",
  roster_published: "פרסום סידור",
  roster_assigned: "שיבוץ ידני",
  roster_removed: "הסרה מהסידור",
  roster_lead_shared: "אישור מוביל משותף",
  roster_lodging_changed: "שינוי לינה בשיבוץ",
  shortfall_approved: "אישור עובד מתחת לחוזה",
  shortfall_approval_removed: "ביטול אישור מתחת לחוזה",
  draft_applied: "החלת טיוטת שיבוץ",
  agent_connected: "חיבור סוכן",
  agent_disconnected: "ניתוק סוכן",
  agent_action_requested: "בקשת פעולה מסוכן",
  agent_action_approved: "אישור פעולה של סוכן",
  agent_action_rejected: "דחיית פעולה של סוכן",
  agent_week_changed: "שינוי בשבוע על ידי סוכן",
  agent_change: "שינוי על ידי סוכן",
};

function entryColor(action: string) {
  if (/(rejected|_blocked|deactivated|cancelled|removed|retired)$/.test(action)) return "red";
  if (/(approved|unblocked|reactivated|restored|assigned|published)$/.test(action)) return "green";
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
