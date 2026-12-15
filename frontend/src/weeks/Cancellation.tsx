import { Badge, Button, Group, Modal, Radio, Stack, Text, Textarea } from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { CANCEL_KIND_LABEL, CANCEL_KINDS, CANCEL_LABEL, cancelledWorker } from "./cancelText";

type ShiftOut = components["schemas"]["ShiftOut"];
type PositionOut = components["schemas"]["PositionOut"];
type CancelLabel = components["schemas"]["CancelLabel"];

/** A red tag on a cancelled shift; nothing on one that is held. */
export function CancelBadge({ shift, fullWidth }: { shift: ShiftOut; fullWidth?: boolean }) {
  if (!shift.cancellation) return null;
  return (
    <Badge size="sm" color="red" variant="filled" fullWidth={fullWidth}>
      {CANCEL_LABEL[shift.cancellation.label]}
    </Badge>
  );
}

/** On a cancelled shift: who was on this position, struck through, or a dash. */
export function CancelledName({
  shift,
  position,
  size = "sm",
}: {
  shift: ShiftOut;
  position: PositionOut;
  size?: "xs" | "sm";
}) {
  const worker = cancelledWorker(shift, position);
  if (!worker) {
    return (
      <Text size={size} c="dimmed" style={{ flex: 1 }}>
        —
      </Text>
    );
  }
  return (
    <Text size={size} c="dimmed" td="line-through" truncate style={{ flex: 1 }}>
      {worker.first_name} {worker.last_name}
    </Text>
  );
}

/** The most a cancellation's description may hold (D34); the server checks it too. */
export const CANCEL_NOTE_LENGTH = 100;

/** Cancel a shift: the manager names the kind and writes why (D34). It then leaves the plan. */
export function CancelShiftModal({
  shift,
  weekStart,
  onClose,
}: {
  shift: ShiftOut | null;
  weekStart: string;
  onClose: () => void;
}) {
  // The dialog is drawn afresh for each shift, so its choice starts from that shift's suggestion.
  return shift ? (
    <CancelDialog key={shift.id} shift={shift} weekStart={weekStart} onClose={onClose} />
  ) : null;
}

function CancelDialog({
  shift,
  weekStart,
  onClose,
}: {
  shift: ShiftOut;
  weekStart: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<CancelLabel>(shift.suggested_cancel_kind ?? "cancelled");
  const [note, setNote] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/shifts/{shift_id}/cancel", {
          params: { path: { shift_id: shift.id }, query: { version: shift.version } },
          body: { kind, note: note.trim() },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      onClose();
    },
  });

  return (
    <Modal opened onClose={onClose} title="ביטול משמרת">
      <Stack>
        <Text size="sm">
          הביטול יפנה את כל העובדים, יוריד את המשמרת מהתכנית השבועית ומהעובדים, ולא ניתן לבטלו.
          מי שהיה משובץ נשמר לצורך תשלום ולסיכום השבועי.
        </Text>
        <Radio.Group
          label="סוג הביטול"
          description="נבחר לפי הזמן שנותר עד ההתייצבות. אפשר לשנות"
          value={kind}
          onChange={(value) => setKind(value as CancelLabel)}
        >
          <Group mt="xs">
            {CANCEL_KINDS.map((option) => (
              <Radio key={option} value={option} label={CANCEL_KIND_LABEL[option]} />
            ))}
          </Group>
        </Radio.Group>
        <Textarea
          label="פירוט"
          required
          autosize
          minRows={2}
          maxLength={CANCEL_NOTE_LENGTH}
          value={note}
          onChange={(event) => setNote(event.currentTarget.value)}
          description={`${note.length}/${CANCEL_NOTE_LENGTH}`}
        />
        <ErrorNote error={mutation.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            חזרה
          </Button>
          <Button
            color="red"
            loading={mutation.isPending}
            disabled={note.trim() === ""}
            onClick={() => mutation.mutate()}
          >
            בטל משמרת
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** Take a shift that is already cancelled off the weekly plan. */
export function HideShiftModal({
  shift,
  weekStart,
  onClose,
}: {
  shift: ShiftOut | null;
  weekStart: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: (target: ShiftOut) =>
      unwrap(
        api.POST("/shifts/{shift_id}/hide", {
          params: { path: { shift_id: target.id }, query: { version: target.version } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      close();
    },
  });

  function close() {
    mutation.reset();
    onClose();
  }

  return (
    <Modal opened={shift !== null} onClose={close} title="הורדה מהשבועית">
      <Stack>
        <Text size="sm">
          המשמרת המבוטלת לא תופיע בשבועית ובסידור המפורסם. מי שהיה משובץ ומתי בוטלה נשמרים
          במערכת.
        </Text>
        <ErrorNote error={mutation.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            חזרה
          </Button>
          <Button
            color="red"
            loading={mutation.isPending}
            onClick={() => shift && mutation.mutate(shift)}
          >
            הורד מהשבועית
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
