import {
  ActionIcon,
  Badge,
  Button,
  Card,
  ColorInput,
  ColorSwatch,
  Group,
  Loader,
  Modal,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import {
  IconArchive,
  IconArchiveOff,
  IconDrone,
  IconEdit,
  IconPlus,
  IconUsers,
} from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { isManager, useMe } from "../auth/session";
import { ErrorNote } from "../layout/ErrorNote";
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
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              ביטול
            </Button>
            <Button type="submit" loading={mutation.isPending}>
              שמור
            </Button>
          </Group>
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
    <Stack maw={700}>
      <Group justify="space-between">
        <Group gap="xs">
          <IconDrone aria-hidden size={24} color="var(--mantine-color-orange-6)" />
          <Title order={2}>כלים</Title>
        </Group>
        <Button leftSection={<IconPlus size={16} />} size="sm" onClick={() => setEditing("new")}>
          כלי חדש
        </Button>
      </Group>

      <Text size="sm" c="dimmed">
        בינתיים המשמרות והשיבוץ עובדים עם 2C ו־3B ובצבעים הקבועים שלהם. כלים חדשים ושינויי
        צבע יופיעו שם בשלבים הבאים.
      </Text>

      <Switch
        label="כלים שיצאו משימוש"
        checked={retired}
        onChange={(event) => setRetired(event.currentTarget.checked)}
      />

      <ErrorNote error={toolsQuery.error ?? move.error} />
      {toolsQuery.isLoading && <Loader size="sm" />}
      {tools.length === 0 && !toolsQuery.isLoading && (
        <Text size="sm" c="dimmed">
          אין כלים
        </Text>
      )}

      <Stack gap="xs">
        {tools.map((tool) => (
          <Card key={tool.id} withBorder p="sm">
            <Group justify="space-between" wrap="nowrap">
              <Group gap="sm" wrap="nowrap">
                <ColorSwatch color={tool.color} aria-label={`צבע ${tool.color}`} />
                <Text fw={600} size="sm">
                  {tool.name}
                </Text>
                {tool.built_in && (
                  <Badge size="sm" variant="light" color="gray">
                    מובנה
                  </Badge>
                )}
              </Group>
              <Group gap={4} wrap="nowrap">
                <Button
                  size="compact-sm"
                  variant="light"
                  leftSection={<IconUsers size={14} />}
                  aria-label={`מוסמכים על ${tool.name}`}
                  onClick={() => setPeople(tool)}
                >
                  מוסמכים
                </Button>
                <Tooltip label="ערוך">
                  <ActionIcon
                    size="sm"
                    variant="subtle"
                    aria-label={`ערוך את ${tool.name}`}
                    onClick={() => setEditing(tool)}
                  >
                    <IconEdit size={15} />
                  </ActionIcon>
                </Tooltip>
                {!tool.built_in && (
                  <Tooltip label={tool.retired ? "החזר לשימוש" : "הוצא משימוש"}>
                    <ActionIcon
                      size="sm"
                      variant="subtle"
                      color={tool.retired ? "green" : "red"}
                      aria-label={
                        tool.retired ? `החזר את ${tool.name} לשימוש` : `הוצא את ${tool.name} משימוש`
                      }
                      loading={move.isPending && move.variables?.id === tool.id}
                      onClick={() => move.mutate(tool)}
                    >
                      {tool.retired ? <IconArchiveOff size={15} /> : <IconArchive size={15} />}
                    </ActionIcon>
                  </Tooltip>
                )}
              </Group>
            </Group>
          </Card>
        ))}
      </Stack>

      {people && <ToolPeopleModal tool={people} onClose={() => setPeople(null)} />}

      {editing && (
        <ToolFormModal
          tool={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </Stack>
  );
}
