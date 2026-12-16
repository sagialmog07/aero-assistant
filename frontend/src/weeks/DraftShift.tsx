import { Alert, Badge, Button, Group, Modal, Stack, Text } from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";

type ShiftOut = components["schemas"]["ShiftOut"];

/** A gray tag on a shift added after its week was published: only managers see it. */
export function DraftBadge({ shift, fullWidth }: { shift: ShiftOut; fullWidth?: boolean }) {
  if (!shift.is_draft) return null;
  return (
    <Badge size="sm" color="gray" variant="filled" fullWidth={fullWidth}>
      טיוטה
    </Badge>
  );
}

/**
 * What a manager does with a draft shift: run the scheduler on it alone (nobody is told), add
 * it to the weekly plan (workers see it and the people on it are told), or remove it (nobody
 * is told). Shows nothing for a shift that is in the plan.
 */
export function DraftActions({ shift }: { shift: ShiftOut }) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState<"add" | "remove" | null>(null);
  const [result, setResult] = useState<string | null>(null);

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["shifts"] });
    queryClient.invalidateQueries({ queryKey: ["today"] });
  };

  const run = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/shifts/{shift_id}/schedule", {
          params: { path: { shift_id: shift.id } },
          body: {},
        }),
      ),
    onSuccess: (outcome) => {
      setResult(`שובצו ${outcome.filled_count}, חסרים ${outcome.missing.length}`);
      refresh();
    },
  });
  const add = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/shifts/{shift_id}/confirm", {
          params: { path: { shift_id: shift.id }, query: { version: shift.version } },
        }),
      ),
    onSuccess: () => {
      setConfirming(null);
      refresh();
    },
  });
  const remove = useMutation({
    mutationFn: () =>
      unwrap(
        api.DELETE("/shifts/{shift_id}", {
          params: { path: { shift_id: shift.id }, query: { version: shift.version } },
        }),
      ),
    onSuccess: () => {
      setConfirming(null);
      refresh();
    },
  });

  if (!shift.is_draft) return null;
  const empty = shift.positions.some((position) => position.person === null);

  return (
    <Stack gap={6} mt="xs">
      <Alert variant="light" color="gray" p="xs">
        <Text size="xs">טיוטה: רק מנהלים רואים אותה, ואף אחד לא מקבל הודעה</Text>
      </Alert>
      {result && (
        <Text size="xs" role="status">
          {result}
        </Text>
      )}
      <ErrorNote error={run.error} />
      <Group gap="xs">
        {empty && (
          <Button
            size="compact-xs"
            variant="light"
            loading={run.isPending}
            aria-label={`הרץ שיבוץ למשמרת ${shift.id}`}
            onClick={() => run.mutate()}
          >
            הרץ שיבוץ
          </Button>
        )}
        <Button size="compact-xs" variant="filled" onClick={() => setConfirming("add")}>
          הוסף לתכנון שבועי
        </Button>
        <Button size="compact-xs" variant="subtle" color="red" onClick={() => setConfirming("remove")}>
          הסר
        </Button>
      </Group>

      <Modal
        opened={confirming === "add"}
        onClose={() => setConfirming(null)}
        title="הוספה לתכנון השבועי"
      >
        <Stack>
          <Text size="sm">
            המשמרת תופיע בשבועית של העובדים, והמשובצים בה יקבלו הודעה. להוסיף?
          </Text>
          <ErrorNote error={add.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setConfirming(null)}>
              ביטול
            </Button>
            <Button loading={add.isPending} onClick={() => add.mutate()}>
              הוסף לתכנון שבועי
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={confirming === "remove"}
        onClose={() => setConfirming(null)}
        title="הסרת משמרת"
      >
        <Stack>
          <Text size="sm">בטוח/ה שאתה רוצה להסיר משמרת זו? היא תרד ללא הודעת ביטול לעובדים.</Text>
          <ErrorNote error={remove.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setConfirming(null)}>
              ביטול
            </Button>
            <Button color="red" loading={remove.isPending} onClick={() => remove.mutate()}>
              הסר משמרת
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
