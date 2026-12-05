import { Button, Group, Modal, Stack, Textarea, TextInput } from "@mantine/core";
import { DateTimePicker } from "@mantine/dates";
import { useForm } from "@mantine/form";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, ApiProblem, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";

type ConstraintOut = components["schemas"]["ConstraintOut"];

interface Props {
  opened: boolean;
  onClose: () => void;
  /** If provided, we're editing an existing constraint (employee or manager view). */
  constraint?: ConstraintOut;
  /** employee_id to set when creating as a manager for another employee */
  employeeId?: number;
  /** Query key to invalidate on success, e.g. ["my-week", weekStart] */
  queryKey: unknown[];
}

function toLocalDate(iso: string): Date {
  return new Date(iso);
}

/** A saved moment is a Date; one chosen in the picker is text in local time. */
function toMoment(value: Date | string | null): string | undefined {
  return value ? new Date(value).toISOString() : undefined;
}

export function ConstraintFormModal({
  opened,
  onClose,
  constraint,
  employeeId,
  queryKey,
}: Props) {
  const queryClient = useQueryClient();
  const isEdit = constraint !== undefined;

  const form = useForm({
    initialValues: {
      start_at: constraint ? toLocalDate(constraint.start_at) : null as Date | null,
      end_at: constraint ? toLocalDate(constraint.end_at) : null as Date | null,
      reason: constraint?.reason ?? "",
      details: constraint?.details ?? "",
    },
  });

  const mutation = useMutation({
    mutationFn: async (values: typeof form.values) => {
      const start = toMoment(values.start_at);
      const end = toMoment(values.end_at);
      if (!start || !end) throw new Error("missing dates");

      if (isEdit) {
        return unwrap(
          api.PUT("/constraints/{constraint_id}", {
            params: { path: { constraint_id: constraint.id } },
            body: {
              start_at: start,
              end_at: end,
              reason: values.reason,
              details: values.details || null,
              version: constraint.version,
            },
          }),
        );
      }
      return unwrap(
        api.POST("/constraints", {
          body: {
            start_at: start,
            end_at: end,
            reason: values.reason,
            details: values.details || null,
            employee_id: employeeId ?? null,
          },
        }),
      );
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey });
      onClose();
      form.reset();
    },
  });

  const stale = mutation.error instanceof ApiProblem && mutation.error.code === "stale_data";

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={isEdit ? "עריכת אילוץ" : "הוספת אילוץ"}
    >
      <form onSubmit={form.onSubmit((v) => mutation.mutate(v))}>
        <Stack>
          <DateTimePicker
            label="התחלה *"
            required
            valueFormat="DD/MM/YYYY HH:mm"
            {...form.getInputProps("start_at")}
          />
          <DateTimePicker
            label="סיום *"
            required
            valueFormat="DD/MM/YYYY HH:mm"
            {...form.getInputProps("end_at")}
          />
          <TextInput
            label="סיבה *"
            required
            maxLength={100}
            placeholder="חתונה, מחויבות משפחתית..."
            {...form.getInputProps("reason")}
          />
          <Textarea
            label="פרטים"
            maxLength={500}
            placeholder="פרטים נוספים (אופציונלי)"
            rows={3}
            {...form.getInputProps("details")}
          />

          {stale ? (
            <ErrorNote error={new Error("הנתונים השתנו בינתיים. סגרו, רעננו ונסו שוב.")} />
          ) : (
            <ErrorNote error={mutation.error} />
          )}

          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              ביטול
            </Button>
            <Button type="submit" loading={mutation.isPending}>
              {isEdit ? "שמור" : "הוסף"}
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}
