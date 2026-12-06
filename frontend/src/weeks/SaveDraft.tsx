/** Saving the week's roster, or one generated option, as a named draft (D23). */
import { Button, Group, Stack, Text, Textarea, TextInput } from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconDeviceFloppy } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { draftsKey } from "./draftQuery";

type SaveOption = components["schemas"]["SaveOption"];

export function SaveDraftForm({
  weekStart,
  option,
}: {
  weekStart: string;
  /** Without it, the roster as it is now is saved. */
  option?: SaveOption;
}) {
  const queryClient = useQueryClient();
  const form = useForm({ initialValues: { name: "", note: "" } });
  const save = useMutation({
    mutationFn: (values: typeof form.values) =>
      unwrap(
        api.POST("/weeks/{week_start}/drafts", {
          params: { path: { week_start: weekStart } },
          body: { name: values.name, note: values.note || null, option: option ?? null },
        }),
      ),
    onSuccess: () => {
      form.reset();
      queryClient.invalidateQueries({ queryKey: draftsKey(weekStart) });
    },
  });

  return (
    <form onSubmit={form.onSubmit((values) => save.mutate(values))}>
      <Stack gap="xs">
        <TextInput label="שם הטיוטה" maxLength={60} required {...form.getInputProps("name")} />
        <Textarea label="הערה" maxLength={500} autosize minRows={1} {...form.getInputProps("note")} />
        <ErrorNote error={save.error} />
        <Group justify="space-between">
          <Text size="sm" c="green" role="status">
            {save.data && !save.isPending ? `נשמרה הטיוטה "${save.data.name}"` : ""}
          </Text>
          <Button
            type="submit"
            variant="light"
            loading={save.isPending}
            leftSection={<IconDeviceFloppy size={16} />}
          >
            שמירה
          </Button>
        </Group>
      </Stack>
    </form>
  );
}

/** A button under a generated option that opens the form. */
export function SaveOptionAsDraft({ weekStart, option }: { weekStart: string; option: SaveOption }) {
  const [open, setOpen] = useState(false);
  if (!open) {
    return (
      <Button variant="subtle" size="compact-sm" onClick={() => setOpen(true)}>
        שמירה כטיוטה
      </Button>
    );
  }
  return (
    <SaveDraftForm
      weekStart={weekStart}
      option={{ seed: option.seed, fingerprint: option.fingerprint }}
    />
  );
}
