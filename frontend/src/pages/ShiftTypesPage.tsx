import {
  ActionIcon,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  NumberInput,
  Stack,
  Text,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconCategory, IconEdit, IconPlus, IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { isManager, useMe } from "../auth/session";
import { ErrorNote } from "../layout/ErrorNote";

type ShiftTypeOut = components["schemas"]["ShiftTypeOut"];

const PLATFORM_LABEL: Record<string, string> = {
  "2c": "פלטפורמה 2c",
  "3b": "פלטפורמה 3b",
};

function ShiftTypeFormModal({
  opened,
  onClose,
  shiftType,
}: {
  opened: boolean;
  onClose: () => void;
  shiftType?: ShiftTypeOut;
}) {
  const queryClient = useQueryClient();
  const isEdit = shiftType !== undefined;

  const form = useForm({
    initialValues: {
      name: shiftType?.name ?? "",
      platform: (shiftType?.platform ?? "2c") as "2c" | "3b",
      operators_required: shiftType?.operators_required ?? 1,
      technicians_required: shiftType?.technicians_required ?? 1,
    },
  });

  const mutation = useMutation({
    mutationFn: (values: typeof form.values) => {
      if (isEdit) {
        return unwrap(
          api.PUT("/shift-types/{type_id}", {
            params: { path: { type_id: shiftType.id } },
            body: { ...values, version: shiftType.version },
          }),
        );
      }
      return unwrap(api.POST("/shift-types", { body: values }));
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shift-types"] });
      onClose();
      form.reset();
    },
  });

  return (
    <Modal opened={opened} onClose={onClose} title={isEdit ? "עריכת סוג משמרת" : "סוג משמרת חדש"}>
      <form onSubmit={form.onSubmit((v) => mutation.mutate(v))}>
        <Stack>
          <TextInput label="שם *" required maxLength={100} {...form.getInputProps("name")} />

          <Stack gap={4}>
            <Text size="sm" fw={500}>פלטפורמה *</Text>
            <Group>
              {(["2c", "3b"] as const).map((p) => (
                <Button
                  key={p}
                  size="xs"
                  variant={form.values.platform === p ? "filled" : "default"}
                  onClick={() => form.setFieldValue("platform", p)}
                >
                  {PLATFORM_LABEL[p]}
                </Button>
              ))}
            </Group>
          </Stack>

          <Group grow>
            <NumberInput
              label="מפעילים נדרשים"
              min={0}
              max={10}
              {...form.getInputProps("operators_required")}
            />
            <NumberInput
              label="טכנאים נדרשים"
              min={0}
              max={10}
              {...form.getInputProps("technicians_required")}
            />
          </Group>

          <ErrorNote error={mutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>ביטול</Button>
            <Button type="submit" loading={mutation.isPending}>
              {isEdit ? "שמור" : "הוסף"}
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}

export function ShiftTypesPage() {
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const [addOpen, setAddOpen] = useState(false);
  const [editType, setEditType] = useState<ShiftTypeOut | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<ShiftTypeOut | null>(null);

  const typesQuery = useQuery({
    queryKey: ["shift-types"],
    queryFn: () => unwrap(api.GET("/shift-types")),
    enabled: !!me,
  });

  const deleteMutation = useMutation({
    mutationFn: (t: ShiftTypeOut) =>
      unwrap(
        api.DELETE("/shift-types/{type_id}", {
          params: { path: { type_id: t.id }, query: { version: t.version } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shift-types"] });
      setDeleteTarget(null);
    },
  });

  if (me && !isManager(me)) return <Navigate to="/" replace />;

  const types = typesQuery.data ?? [];

  return (
    <Stack maw={700}>
      <Group justify="space-between">
        <Group gap="xs">
          <IconCategory aria-hidden size={24} color="var(--mantine-color-orange-6)" />
          <Title order={2}>סוגי משמרות</Title>
        </Group>
        <Button leftSection={<IconPlus size={16} />} size="sm" onClick={() => setAddOpen(true)}>
          סוג חדש
        </Button>
      </Group>

      <ErrorNote error={typesQuery.error} />
      {typesQuery.isLoading && <Loader size="sm" />}

      {types.length === 0 && !typesQuery.isLoading && (
        <Text size="sm" c="dimmed">אין סוגי משמרות</Text>
      )}

      <Stack gap="xs">
        {types.map((t) => (
          <Card key={t.id} withBorder p="sm">
            <Group justify="space-between" wrap="nowrap">
              <Stack gap={2}>
                <Text fw={600} size="sm">{t.name}</Text>
                <Text size="xs" c="dimmed">
                  {PLATFORM_LABEL[t.platform]} · {t.operators_required} מפעילים · {t.technicians_required} טכנאים
                </Text>
              </Stack>
              <Group gap={4} wrap="nowrap">
                <Tooltip label="ערוך">
                  <ActionIcon
                    size="sm"
                    variant="subtle"
                    aria-label="ערוך סוג משמרת"
                    onClick={() => setEditType(t)}
                  >
                    <IconEdit size={15} />
                  </ActionIcon>
                </Tooltip>
                <Tooltip label="מחק">
                  <ActionIcon
                    size="sm"
                    variant="subtle"
                    color="red"
                    aria-label="מחק סוג משמרת"
                    onClick={() => setDeleteTarget(t)}
                  >
                    <IconTrash size={15} />
                  </ActionIcon>
                </Tooltip>
              </Group>
            </Group>
          </Card>
        ))}
      </Stack>

      <ShiftTypeFormModal
        key={editType?.id ?? "new"}
        opened={addOpen || editType !== null}
        onClose={() => { setAddOpen(false); setEditType(null); }}
        shiftType={editType ?? undefined}
      />

      <Modal
        opened={deleteTarget !== null}
        onClose={() => setDeleteTarget(null)}
        title="מחיקת סוג משמרת"
      >
        <Stack>
          <Text size="sm">האם למחוק את "{deleteTarget?.name}"?</Text>
          <ErrorNote error={deleteMutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeleteTarget(null)}>ביטול</Button>
            <Button
              color="red"
              loading={deleteMutation.isPending}
              onClick={() => deleteTarget && deleteMutation.mutate(deleteTarget)}
            >
              מחק
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
