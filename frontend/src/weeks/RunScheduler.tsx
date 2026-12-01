import {
  Alert,
  Badge,
  Button,
  Group,
  Modal,
  Stack,
  Text,
} from "@mantine/core";
import { IconBolt, IconAlertTriangle } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import { messageFor } from "../api/messages";
import type { components } from "../api/schema";

type NewRunOut = components["schemas"]["NewRunOut"];

const ROLE: Record<string, string> = { operator: "מפעיל", technician: "טכנאי" };

export function RunSchedulerButton({ weekStart }: { weekStart: string }) {
  const [open, setOpen] = useState(false);
  const [result, setResult] = useState<NewRunOut | null>(null);

  return (
    <>
      <Button
        leftSection={<IconBolt size={16} />}
        variant="filled"
        onClick={() => { setResult(null); setOpen(true); }}
      >
        הרץ שיבוץ
      </Button>
      <RunModal
        weekStart={weekStart}
        open={open}
        result={result}
        onResult={setResult}
        onClose={() => setOpen(false)}
      />
    </>
  );
}

function RunModal({
  weekStart,
  open,
  result,
  onResult,
  onClose,
}: {
  weekStart: string;
  open: boolean;
  result: NewRunOut | null;
  onResult: (r: NewRunOut) => void;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();

  const runMutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/weeks/{week_start}/schedule", {
          params: { path: { week_start: weekStart } },
          body: {},
        }),
      ),
    onSuccess: (data) => {
      onResult(data);
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      queryClient.invalidateQueries({ queryKey: ["warnings", weekStart] });
    },
  });

  return (
    <Modal
      opened={open}
      onClose={onClose}
      title="הרצת שיבוץ אוטומטי"
      size="md"
    >
      <Stack>
        {!result ? (
          <>
            <Text size="sm">
              הרצת השיבוץ תמלא עמדות פנויות ולא תשנה שיבוצים קיימים.
            </Text>
            {runMutation.error && (
              <Alert color="red" icon={<IconAlertTriangle size={16} />}>
                {messageFor(runMutation.error)}
              </Alert>
            )}
            <Group justify="flex-end">
              <Button variant="default" onClick={onClose}>
                ביטול
              </Button>
              <Button
                leftSection={<IconBolt size={16} />}
                loading={runMutation.isPending}
                onClick={() => runMutation.mutate()}
              >
                הרץ
              </Button>
            </Group>
          </>
        ) : (
          <RunResult result={result} onClose={onClose} />
        )}
      </Stack>
    </Modal>
  );
}

function RunResult({ result, onClose }: { result: NewRunOut; onClose: () => void }) {
  return (
    <Stack>
      <Group>
        <Badge color="green" size="lg">
          שובצו {result.filled_count} עמדות
        </Badge>
        {result.timed_out && (
          <Badge color="orange" size="lg">
            הופסק בזמן
          </Badge>
        )}
      </Group>

      {result.not_submitted.length > 0 && (
        <Alert color="yellow" title="לא שלחו שבועם" icon={<IconAlertTriangle size={16} />}>
          {result.not_submitted.map((p) => `${p.first_name} ${p.last_name}`).join(", ")}
        </Alert>
      )}

      {result.missing.length > 0 && (
        <div>
          <Text size="sm" fw={600} c="red" mb="xs">
            עמדות חסרות ({result.missing.length})
          </Text>
          <Stack gap="xs">
            {result.missing.map((m) => (
              <div key={`${m.shift_id}-${m.slot_id}`}>
                <Text size="sm">
                  משמרת {m.shift_id} — {ROLE[m.job_role] ?? m.job_role} עמדה {m.position}
                  {m.reason === "time_limit" && (
                    <Badge color="gray" size="xs" ms="xs">
                      לא הגיע לעמדה זו
                    </Badge>
                  )}
                </Text>
                {m.options.length > 0 && (
                  <Text size="xs" c="dimmed">
                    אפשרויות: {m.options.map((p) => `${p.first_name} ${p.last_name}`).join(", ")}
                  </Text>
                )}
              </div>
            ))}
          </Stack>
        </div>
      )}

      {result.missing.length === 0 && (
        <Alert color="green">כל העמדות שובצו בהצלחה</Alert>
      )}

      <Button onClick={onClose} mt="sm">
        סגור
      </Button>
    </Stack>
  );
}
