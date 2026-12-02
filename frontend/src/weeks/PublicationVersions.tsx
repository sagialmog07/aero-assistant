import { Badge, Button, Card, Group, Loader, Modal, Stack, Text } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import { formatDateTime } from "../lib/dates";
import { ErrorNote } from "../layout/ErrorNote";
import { formatTime, PLATFORM, roleName } from "./shiftText";

/** Every time the week was published, and the roster each time showed. General managers. */
export function PublicationVersionsButton({ weekStart }: { weekStart: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="subtle" size="compact-sm" onClick={() => setOpen(true)}>
        גרסאות שפורסמו
      </Button>
      <Modal opened={open} onClose={() => setOpen(false)} title="גרסאות שפורסמו" size="lg">
        {open && <Versions weekStart={weekStart} />}
      </Modal>
    </>
  );
}

function Versions({ weekStart }: { weekStart: string }) {
  const [chosen, setChosen] = useState<number | null>(null);
  const versions = useQuery({
    queryKey: ["publications", weekStart],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/publications", {
          params: { path: { week_start: weekStart }, query: { limit: 100 } },
        }),
      ),
  });

  if (chosen !== null) {
    return <Version weekStart={weekStart} number={chosen} onBack={() => setChosen(null)} />;
  }
  return (
    <Stack gap="xs">
      <ErrorNote error={versions.error} />
      {versions.isLoading && <Loader size="sm" />}
      {versions.data?.versions.length === 0 && (
        <Text size="sm" c="dimmed">
          אין גרסאות
        </Text>
      )}
      {versions.data?.versions.map((version) => (
        <Card key={version.number} withBorder p="sm">
          <Group justify="space-between" wrap="nowrap">
            <div>
              <Text size="sm" fw={600}>
                גרסה {version.number}
              </Text>
              <Text size="xs" c="dimmed">
                {formatDateTime(version.published_at)} · {version.published_by_name}
              </Text>
            </div>
            <Button size="compact-sm" variant="light" onClick={() => setChosen(version.number)}>
              הצגה
            </Button>
          </Group>
        </Card>
      ))}
    </Stack>
  );
}

function Version({
  weekStart,
  number,
  onBack,
}: {
  weekStart: string;
  number: number;
  onBack: () => void;
}) {
  const version = useQuery({
    queryKey: ["publication-version", weekStart, number],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/publications/{number}", {
          params: { path: { week_start: weekStart, number } },
        }),
      ),
  });

  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Text fw={600}>גרסה {number}</Text>
        <Button size="compact-sm" variant="default" onClick={onBack}>
          חזרה לרשימה
        </Button>
      </Group>
      <ErrorNote error={version.error} />
      {version.isLoading && <Loader size="sm" />}
      {version.data?.shifts.map((shift) => (
        <Card key={shift.shift_id} withBorder p="sm">
          <Group gap="xs" mb={4}>
            <Text size="sm" fw={600}>
              {formatDateTime(shift.report_at)}–{formatTime(shift.end_at)}
            </Text>
            <Badge size="sm" variant="light">
              {PLATFORM[shift.platform] ?? shift.platform}
            </Badge>
            {shift.cancelled && (
              <Badge size="sm" color="gray">
                בוטלה
              </Badge>
            )}
            <Text size="sm" c="dimmed">
              {shift.location}
            </Text>
          </Group>
          {!shift.cancelled &&
            shift.positions.map((position) => (
              <Group key={`${position.job_role}-${position.position}`} gap="xs">
                <Text size="sm" c="dimmed">
                  {roleName(position.job_role, position.position)}:
                </Text>
                {position.employee_name ? (
                  <Text size="sm">{position.employee_name}</Text>
                ) : (
                  <Badge size="sm" color="red" variant="light">
                    חסר
                  </Badge>
                )}
              </Group>
            ))}
        </Card>
      ))}
    </Stack>
  );
}
