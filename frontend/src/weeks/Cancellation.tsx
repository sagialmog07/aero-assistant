import { Badge, Button, Checkbox, Group, Modal, Stack, Text } from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { CANCEL_LABEL, cancelledWorker } from "./cancelText";

type ShiftOut = components["schemas"]["ShiftOut"];
type PositionOut = components["schemas"]["PositionOut"];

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

/** Cancel a shift, and if the manager wants, take it off the weekly plan at once. */
export function CancelShiftModal({
  shift,
  weekStart,
  onClose,
}: {
  shift: ShiftOut | null;
  weekStart: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [hide, setHide] = useState(false);
  const mutation = useMutation({
    mutationFn: (target: ShiftOut) =>
      unwrap(
        api.POST("/shifts/{shift_id}/cancel", {
          params: { path: { shift_id: target.id }, query: { version: target.version, hide } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      close();
    },
  });

  function close() {
    setHide(false);
    mutation.reset();
    onClose();
  }

  return (
    <Modal opened={shift !== null} onClose={close} title="ביטול משמרת">
      <Stack>
        <Text size="sm">
          האם לבטל את המשמרת? הביטול יפנה את כל העובדים ולא ניתן לבטלו. מי שהיה משובץ נשמר
          לצורך תשלום.
        </Text>
        <Checkbox
          label="להוריד מהתכנית השבועית"
          description="המשמרת לא תופיע בשבועית ובסידור המפורסם, אבל נשמרת במערכת"
          checked={hide}
          onChange={(event) => setHide(event.currentTarget.checked)}
        />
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
