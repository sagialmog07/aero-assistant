import { Card, Group, Modal, Stack, Text, TextInput } from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconMapPin } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { isManager, useMe } from "../../auth/session";
import { CatalogActions, CatalogPage } from "../../layout/CatalogPage";
import { ErrorNote } from "../../layout/ErrorNote";
import { FormButtons } from "../../layout/FormButtons";
import { formatDuration, parseDuration } from "../../weeks/siteTimes";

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
          <FormButtons onCancel={onClose} saving={mutation.isPending} submitLabel="שמור" />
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
    <CatalogPage
      icon={<IconMapPin aria-hidden size={24} color="var(--mantine-color-orange-6)" />}
      title="אתרים"
      addLabel="אתר חדש"
      onAdd={() => setEditing("new")}
      retiredLabel="אתרים שיצאו משימוש"
      retired={retired}
      onRetiredChange={setRetired}
      error={sitesQuery.error ?? move.error}
      loading={sitesQuery.isLoading}
      isEmpty={sites.length === 0}
      emptyText="אין אתרים"
      cards={sites.map((site) => (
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
            <CatalogActions
              editLabel="ערוך אתר"
              onEdit={() => setEditing(site)}
              retired={site.retired}
              moveLabel={site.retired ? "החזר אתר לשימוש" : "הוצא אתר משימוש"}
              moving={move.isPending && move.variables?.id === site.id}
              onMove={() => move.mutate(site)}
            />
          </Group>
        </Card>
      ))}
    >
      {editing && (
        <SiteFormModal
          site={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </CatalogPage>
  );
}
