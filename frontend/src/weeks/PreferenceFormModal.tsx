import { Button, Group, Modal, Stack, TextInput } from "@mantine/core";
import { DatePickerInput } from "@mantine/dates";
import { useForm } from "@mantine/form";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, ApiProblem, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";

type PreferenceOut = components["schemas"]["PreferenceOut"];

interface Props {
  opened: boolean;
  onClose: () => void;
  preference?: PreferenceOut;
  employeeId?: number;
  queryKey: unknown[];
}

export function PreferenceFormModal({
  opened,
  onClose,
  preference,
  employeeId,
  queryKey,
}: Props) {
  const queryClient = useQueryClient();
  const isEdit = preference !== undefined;

  const form = useForm({
    initialValues: {
      // "YYYY-MM-DD", which is also what the picker answers with.
      day: (preference?.day ?? null) as string | null,
      note: preference?.note ?? "",
    },
  });

  const mutation = useMutation({
    mutationFn: async (values: typeof form.values) => {
      if (!values.day) throw new Error("missing day");
      const dayStr = values.day;

      if (isEdit) {
        return unwrap(
          api.PUT("/preferences/{preference_id}", {
            params: { path: { preference_id: preference.id } },
            body: {
              day: dayStr,
              note: values.note || null,
              version: preference.version,
            },
          }),
        );
      }
      return unwrap(
        api.POST("/preferences", {
          body: {
            day: dayStr,
            note: values.note || null,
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
      title={isEdit ? "עריכת העדפה" : "הוספת יום מועדף"}
    >
      <form onSubmit={form.onSubmit((v) => mutation.mutate(v))}>
        <Stack>
          <DatePickerInput
            label="יום *"
            required
            valueFormat="DD/MM/YYYY"
            {...form.getInputProps("day")}
          />
          <TextInput
            label="הערה"
            maxLength={200}
            placeholder="הערה (אופציונלי)"
            {...form.getInputProps("note")}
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
