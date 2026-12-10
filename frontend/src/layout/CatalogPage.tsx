import { ActionIcon, Button, Group, Loader, Stack, Switch, Text, Title, Tooltip } from "@mantine/core";
import { IconArchive, IconArchiveOff, IconEdit, IconPlus } from "@tabler/icons-react";
import type { ReactNode } from "react";

import { ErrorNote } from "./ErrorNote";

interface PageProps {
  icon: ReactNode;
  title: string;
  addLabel: string;
  onAdd: () => void;
  /** The switch that shows the retired ones instead. */
  retiredLabel: string;
  retired: boolean;
  onRetiredChange: (retired: boolean) => void;
  error: Error | null;
  loading: boolean;
  isEmpty: boolean;
  emptyText: string;
  /** One card per item. */
  cards: ReactNode;
  /** The dialogs the page opens. */
  children?: ReactNode;
}

/** A list a manager keeps, where items are retired rather than deleted: sites and tools. */
export function CatalogPage(props: PageProps) {
  return (
    <Stack maw={700}>
      <Group justify="space-between">
        <Group gap="xs">
          {props.icon}
          <Title order={2}>{props.title}</Title>
        </Group>
        <Button leftSection={<IconPlus size={16} />} size="sm" onClick={props.onAdd}>
          {props.addLabel}
        </Button>
      </Group>

      <Switch
        label={props.retiredLabel}
        checked={props.retired}
        onChange={(event) => props.onRetiredChange(event.currentTarget.checked)}
      />

      <ErrorNote error={props.error} />
      {props.loading && <Loader size="sm" />}
      {props.isEmpty && !props.loading && (
        <Text size="sm" c="dimmed">
          {props.emptyText}
        </Text>
      )}

      <Stack gap="xs">{props.cards}</Stack>

      {props.children}
    </Stack>
  );
}

interface ActionProps {
  editLabel: string;
  onEdit: () => void;
  retired: boolean;
  moveLabel: string;
  moving: boolean;
  onMove: () => void;
  /** Buttons of this kind of item only, before edit. */
  children?: ReactNode;
}

/** The buttons at the end of a card: edit, and retire or bring back. */
export function CatalogActions(props: ActionProps) {
  return (
    <Group gap={4} wrap="nowrap">
      {props.children}
      <Tooltip label="ערוך">
        <ActionIcon size="sm" variant="subtle" aria-label={props.editLabel} onClick={props.onEdit}>
          <IconEdit size={15} />
        </ActionIcon>
      </Tooltip>
      <Tooltip label={props.retired ? "החזר לשימוש" : "הוצא משימוש"}>
        <ActionIcon
          size="sm"
          variant="subtle"
          color={props.retired ? "green" : "red"}
          aria-label={props.moveLabel}
          loading={props.moving}
          onClick={props.onMove}
        >
          {props.retired ? <IconArchiveOff size={15} /> : <IconArchive size={15} />}
        </ActionIcon>
      </Tooltip>
    </Group>
  );
}
