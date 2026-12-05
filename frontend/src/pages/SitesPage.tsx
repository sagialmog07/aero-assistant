import {
  ActionIcon,
  Button,
  Card,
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
import { IconArchive, IconArchiveOff, IconEdit, IconMapPin, IconPlus } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { isManager, useMe } from "../auth/session";
import { ErrorNote } from "../layout/ErrorNote";
import { formatDuration, parseDuration } from "../weeks/siteTimes";

type SiteOut = components["schemas"]["SiteOut"];

const DURATIONS = [
  ["to_takeoff", "מהגעה למשרד עד המראה"],
  ["flight", "מהמראה עד נחיתה"],
  ["to_end", "מנחיתה עד סיום"],
] as const;

function SiteFormModal({ site, onClose }: { site: SiteOut | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const written = (minutes: number | undefined) =>
    minutes === undefined ? "" : formatDuration(minutes);
  const duration = (value: string) =>
    parseDuration(value) === null ? "כתבו שעות:דקות, למשל 3:00" : null;

  const form = useForm({
    initialValues: {
      name: site?.name ?? "",
      to_takeoff: written(site?.to_takeoff_minutes),
      flight: written(site?.flight_minutes),
      to_end: written(site?.to_end_minutes),
    },
    validate: { to_takeoff: duration, flight: duration, to_end: duration },
  });

  const mutation = useMutation({
    mutationFn: (values: typeof form.values) => {
      const body = {
        name: values.name,
        to_takeoff_minutes: parseDuration(values.to_takeoff)!,
        flight_minutes: parseDuration(values.flight)!,
        to_end_minutes: parseDuration(values.to_end)!,
      };
      return site
        ? unwrap(
            api.PUT("/sites/{site_id}", {
              params: { path: { site_id: site.id } },
              body: { ...body, version: site.version },
            }),
          )
        : unwrap(api.POST("/sites", { body }));
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sites"] });
      onClose();
    },
  });

  return (
    <Modal opened onClose={onClose} title={site ? "עריכת אתר" : "אתר חדש"}>
      <form onSubmit={form.onSubmit((values) => mutation.mutate(values))}>
        <Stack>
          <TextInput label="שם האתר" required maxLength={100} {...form.getInputProps("name")} />
          {DURATIONS.map(([field, label]) => (
            <TextInput
              key={field}
              label={label}
              placeholder="3:00"
              required
              dir="ltr"
              {...form.getInputProps(field)}
            />
          ))}
          {site && (
            <Text size="xs" c="dimmed">
              משמרות קיימות שומרות על השעות שלהן.
            </Text>
          )}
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

export function SitesPage() {
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const [retired, setRetired] = useState(false);
  // "new" for the empty form, a site to edit it.
  const [editing, setEditing] = useState<SiteOut | "new" | null>(null);

  const sitesQuery = useQuery({
    queryKey: ["sites", { retired }],
    queryFn: () => unwrap(api.GET("/sites", { params: { query: { retired } } })),
    enabled: !!me && isManager(me),
  });

  const move = useMutation({
    mutationFn: (site: SiteOut) =>
      unwrap(
        api.POST(site.retired ? "/sites/{site_id}/restore" : "/sites/{site_id}/retire", {
          params: { path: { site_id: site.id }, query: { version: site.version } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["sites"] }),
  });

  if (me && !isManager(me)) return <Navigate to="/" replace />;

  const sites = sitesQuery.data ?? [];

  return (
    <Stack maw={700}>
      <Group justify="space-between">
        <Group gap="xs">
          <IconMapPin aria-hidden size={24} color="var(--mantine-color-orange-6)" />
          <Title order={2}>אתרים</Title>
        </Group>
        <Button leftSection={<IconPlus size={16} />} size="sm" onClick={() => setEditing("new")}>
          אתר חדש
        </Button>
      </Group>

      <Switch
        label="אתרים שיצאו משימוש"
        checked={retired}
        onChange={(event) => setRetired(event.currentTarget.checked)}
      />

      <ErrorNote error={sitesQuery.error ?? move.error} />
      {sitesQuery.isLoading && <Loader size="sm" />}
      {sites.length === 0 && !sitesQuery.isLoading && (
        <Text size="sm" c="dimmed">
          אין אתרים
        </Text>
      )}

      <Stack gap="xs">
        {sites.map((site) => (
          <Card key={site.id} withBorder p="sm">
            <Group justify="space-between" wrap="nowrap">
              <Stack gap={2}>
                <Text fw={600} size="sm">
                  {site.name}
                </Text>
                {DURATIONS.map(([field, label]) => (
                  <Text key={field} size="xs" c="dimmed">
                    {label}: {formatDuration(site[`${field}_minutes`])}
                  </Text>
                ))}
              </Stack>
              <Group gap={4} wrap="nowrap">
                <Tooltip label="ערוך">
                  <ActionIcon
                    size="sm"
                    variant="subtle"
                    aria-label="ערוך אתר"
                    onClick={() => setEditing(site)}
                  >
                    <IconEdit size={15} />
                  </ActionIcon>
                </Tooltip>
                <Tooltip label={site.retired ? "החזר לשימוש" : "הוצא משימוש"}>
                  <ActionIcon
                    size="sm"
                    variant="subtle"
                    color={site.retired ? "green" : "red"}
                    aria-label={site.retired ? "החזר אתר לשימוש" : "הוצא אתר משימוש"}
                    loading={move.isPending && move.variables?.id === site.id}
                    onClick={() => move.mutate(site)}
                  >
                    {site.retired ? <IconArchiveOff size={15} /> : <IconArchive size={15} />}
                  </ActionIcon>
                </Tooltip>
              </Group>
            </Group>
          </Card>
        ))}
      </Stack>

      {editing && (
        <SiteFormModal
          site={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </Stack>
  );
}
