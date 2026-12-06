import { Button, Group, Modal, Stack, Text, Textarea } from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { formatDateTime } from "../lib/dates";

type ShiftOut = components["schemas"]["ShiftOut"];

export const SWAP_NOTE_LENGTH = 200;

/** A worker asks to be replaced on their own position. Everyone who could fill it is told. */
export function AskSwapModal({
  shift,
  onClose,
}: {
  shift: ShiftOut | null;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const mutation = useMutation({
    mutationFn: (target: ShiftOut) =>
      unwrap(
        api.POST("/swaps", {
          body: {
            shift_id: target.id,
            note: note.trim() === "" ? null : note.trim(),
          },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["swaps"] });
      queryClient.invalidateQueries({ queryKey: ["public-shifts"] });
      close();
    },
  });

  function close() {
    setNote("");
    mutation.reset();
    onClose();
  }

  return (
    <Modal opened={shift !== null} onClose={close} title="בקשת חילוף">
      <Stack>
        {shift && (
          <Text size="sm">
            לבקש חילוף במשמרת {formatDateTime(shift.report_at)},{" "}
            {shift.location}? ההודעה תישלח לכל מי שמתאים לעמדה שלך, ומנהל יאשר
            מי יחליף.
          </Text>
        )}
        <Textarea
          label="הערה (לא חובה)"
          description="למשל: מי שאפשר לפנות אליו"
          maxLength={SWAP_NOTE_LENGTH}
          value={note}
          onChange={(event) => setNote(event.currentTarget.value)}
          autosize
          minRows={2}
        />
        <ErrorNote error={mutation.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            חזרה
          </Button>
          <Button
            loading={mutation.isPending}
            onClick={() => shift && mutation.mutate(shift)}
          >
            שלח בקשה
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
