import {
  Button,
  Card,
  ColorInput,
  ColorSwatch,
  Group,
  Modal,
  Stack,
  Text,
  TextInput,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconDrone, IconUsers } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { isManager, useMe } from "../../auth/session";
import { CatalogActions, CatalogPage } from "../../layout/CatalogPage";
import { ErrorNote } from "../../layout/ErrorNote";
import { FormButtons } from "../../layout/FormButtons";
import { ToolPeopleModal } from "./ToolPeopleModal";

type ToolOut = components["schemas"]["ToolOut"];

const HEX = /^#[0-9a-f]{6}$/i;

function ToolFormModal({ tool, onClose }: { tool: ToolOut | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const form = useForm({
    initialValues: { name: tool?.name ?? "", color: tool?.color ?? "#1c7ed6" },
    validate: { color: (value) => (HEX.test(value) ? null : "בחרו צבע, למשל #1c7ed6") },
  });

  const mutation = useMutation({
    mutationFn: (body: typeof form.values) =>
      tool
        ? unwrap(
            api.PUT("/tools/{tool_id}", {
              params: { path: { tool_id: tool.id } },
              body: { ...body, version: tool.version },
            }),
          )
        : unwrap(api.POST("/tools", { body })),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["tools"] });
      onClose();
    },
  });

  return (
    <Modal opened onClose={onClose} title={tool ? "עריכת כלי" : "כלי חדש"}>
      <form onSubmit={form.onSubmit((values) => mutation.mutate(values))}>
        <Stack>
          <TextInput label="שם הכלי" required maxLength={20} {...form.getInputProps("name")} />
          <ColorInput
            label="צבע"
            description="בוחרים כל צבע, או כותבים אותו כקוד"
            required
            format="hex"
            dir="ltr"
            {...form.getInputProps("color")}
          />
          <ErrorNote error={mutation.error} />
          <FormButtons onCancel={onClose} saving={mutation.isPending} submitLabel="שמור" />
        </Stack>
      </form>
    </Modal>
  );
}

export function ToolsPage() {
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const [retired, setRetired] = useState(false);
  // "new" for the empty form, a tool to edit it.
  const [editing, setEditing] = useState<ToolOut | "new" | null>(null);

  const toolsQuery = useQuery({
    queryKey: ["tools", { retired }],
    queryFn: () => unwrap(api.GET("/tools", { params: { query: { retired } } })),
    enabled: !!me && isManager(me),
  });

  const move = useMutation({
    mutationFn: (tool: ToolOut) =>
      unwrap(
        api.POST(tool.retired ? "/tools/{tool_id}/restore" : "/tools/{tool_id}/retire", {
          params: { path: { tool_id: tool.id }, query: { version: tool.version } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["tools"] }),
  });

  const [people, setPeople] = useState<ToolOut | null>(null);

  if (me && !isManager(me)) return <Navigate to="/" replace />;

  const tools = toolsQuery.data ?? [];

  return (
    <CatalogPage
      icon={<IconDrone aria-hidden size={24} color="var(--mantine-color-orange-6)" />}
      title="כלים"
      addLabel="כלי חדש"
      onAdd={() => setEditing("new")}
      retiredLabel="כלים שיצאו משימוש"
      retired={retired}
      onRetiredChange={setRetired}
      error={toolsQuery.error ?? move.error}
      loading={toolsQuery.isLoading}
      isEmpty={tools.length === 0}
      emptyText="אין כלים"
      cards={tools.map((tool) => (
        <Card key={tool.id} withBorder p="sm">
          <Group justify="space-between" wrap="nowrap">
            <Group gap="sm" wrap="nowrap">
              <ColorSwatch color={tool.color} aria-label={`צבע ${tool.color}`} />
              <Text fw={600} size="sm">
                {tool.name}
              </Text>
            </Group>
            <CatalogActions
              editLabel={`ערוך את ${tool.name}`}
              onEdit={() => setEditing(tool)}
              retired={tool.retired}
              moveLabel={tool.retired ? `החזר את ${tool.name} לשימוש` : `הוצא את ${tool.name} משימוש`}
              moving={move.isPending && move.variables?.id === tool.id}
              onMove={() => move.mutate(tool)}
            >
              <Button
                size="compact-sm"
                variant="light"
                leftSection={<IconUsers size={14} />}
                aria-label={`מוסמכים על ${tool.name}`}
                onClick={() => setPeople(tool)}
              >
                מוסמכים
              </Button>
            </CatalogActions>
          </Group>
        </Card>
      ))}
    >
      {people && <ToolPeopleModal tool={people} onClose={() => setPeople(null)} />}

      {editing && (
        <ToolFormModal
          tool={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </CatalogPage>
  );
}
