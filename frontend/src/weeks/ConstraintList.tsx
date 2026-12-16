import { ActionIcon, Badge, Button, Card, Group, Modal, Stack, Text, Tooltip } from "@mantine/core";
import { IconEdit, IconPlus, IconTrash } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { ConstraintFormModal } from "./ConstraintFormModal";
import { formatMoment } from "./entryText";

type ConstraintOut = components["schemas"]["ConstraintOut"];

interface Props {
  constraints: ConstraintOut[];
  canAdd: boolean;
  /** Whether this viewer may edit and delete that constraint. */
  canChange: (constraint: ConstraintOut) => boolean;
  /** A manager also sees which of their constraints the employee changed. */
  showReplaced?: boolean;
  /** Whose constraint a manager adds; left out for one's own. */
  employeeId?: number;
  /** The week's query, refreshed after every change. */
  queryKey: unknown[];
}

/** The week's constraints, with their add, edit and delete dialogs. */
export function ConstraintList({
  constraints,
  canAdd,
  canChange,
  showReplaced,
  employeeId,
  queryKey,
}: Props) {
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<ConstraintOut | null>(null);
  const [deleting, setDeleting] = useState<ConstraintOut | null>(null);

  const deletion = useMutation({
    mutationFn: (c: ConstraintOut) =>
      unwrap(
        api.DELETE("/constraints/{constraint_id}", {
          params: { path: { constraint_id: c.id }, query: { version: c.version } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey });
      setDeleting(null);
    },
  });

  return (
    <>
      <Stack gap="xs">
        <Group justify="space-between">
          <Text fw={600}>אילוצים</Text>
          {canAdd && (
            <Button
              size="compact-sm"
              leftSection={<IconPlus size={14} />}
              onClick={() => setAdding(true)}
            >
              הוסף אילוץ
            </Button>
          )}
        </Group>

        {constraints.length === 0 ? (
          <Text size="sm" c="dimmed">
            אין אילוצים
          </Text>
        ) : (
          constraints.map((c) => (
            <Card key={c.id} withBorder p="sm">
              <Group justify="space-between" wrap="nowrap">
                <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
                  <Text size="sm" fw={500}>
                    <span dir="ltr">{formatMoment(c.start_at)} – {formatMoment(c.end_at)}</span>
                  </Text>
                  <Text size="sm">{c.reason}</Text>
                  {c.details && (
                    <Text size="xs" c="dimmed">
                      {c.details}
                    </Text>
                  )}
                  {c.set_by_manager && (
                    <Badge size="xs" variant="dot" color="blue">
                      נקבע על ידי מנהל
                    </Badge>
                  )}
                  {showReplaced && c.replaced_by_owner && (
                    <Badge size="xs" variant="dot" color="orange">
                      העובד שינה
                    </Badge>
                  )}
                </Stack>
                {canChange(c) && (
                  <Group gap={4} wrap="nowrap">
                    <Tooltip label="ערוך">
                      <ActionIcon
                        size="sm"
                        variant="subtle"
                        aria-label="ערוך אילוץ"
                        onClick={() => setEditing(c)}
                      >
                        <IconEdit size={15} />
                      </ActionIcon>
                    </Tooltip>
                    <Tooltip label="מחק">
                      <ActionIcon
                        size="sm"
                        variant="subtle"
                        color="red"
                        aria-label="מחק אילוץ"
                        onClick={() => setDeleting(c)}
                      >
                        <IconTrash size={15} />
                      </ActionIcon>
                    </Tooltip>
                  </Group>
                )}
              </Group>
            </Card>
          ))
        )}
      </Stack>

      <ConstraintFormModal
        key={`constraint-${editing?.id ?? "new"}`}
        opened={adding || editing !== null}
        onClose={() => {
          setAdding(false);
          setEditing(null);
        }}
        constraint={editing ?? undefined}
        employeeId={employeeId}
        queryKey={queryKey}
      />

      <Modal opened={deleting !== null} onClose={() => setDeleting(null)} title="מחיקת אילוץ">
        <Stack>
          <Text size="sm">האם למחוק את האילוץ?</Text>
          <ErrorNote error={deletion.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeleting(null)}>
              ביטול
            </Button>
            <Button
              color="red"
              loading={deletion.isPending}
              onClick={() => deleting && deletion.mutate(deleting)}
            >
              מחק
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
