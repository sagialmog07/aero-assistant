import { ActionIcon, Button, Group, Modal, Select, Stack, TextInput, Tooltip } from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconArchive, IconArchiveOff, IconEdit } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { isManager, useMe } from "../../auth/session";
import { OrbiterPlaneIcon } from "../../brand/aircraft/icons";
import { CatalogPage } from "../../layout/CatalogPage";
import { ErrorNote } from "../../layout/ErrorNote";
import { FormButtons } from "../../layout/FormButtons";
import { AircraftGroups } from "../shared/AircraftGroups";

type AircraftOut = components["schemas"]["AircraftOut"];

function AircraftFormModal({
  aircraft,
  onClose,
}: {
  aircraft: AircraftOut | null;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const tools = useQuery({
    queryKey: ["tools", { retired: false }],
    queryFn: () =>
      unwrap(api.GET("/tools", { params: { query: { retired: false } } })),
  });
  const form = useForm({
    initialValues: {
      tool_id: aircraft ? String(aircraft.tool_id) : "",
      tail_number: aircraft?.tail_number ?? "",
    },
    validate: { tool_id: (value) => (value ? null : "בחרו סוג מטוס") },
  });

  const mutation = useMutation({
    mutationFn: (values: typeof form.values) => {
      const body = {
        tool_id: Number(values.tool_id),
        tail_number: values.tail_number,
      };
      return aircraft
        ? unwrap(
            api.PUT("/aircraft/{aircraft_id}", {
              params: { path: { aircraft_id: aircraft.id } },
              body: { ...body, version: aircraft.version },
            }),
          )
        : unwrap(api.POST("/aircraft", { body }));
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["aircraft"] });
      onClose();
    },
  });

  return (
    <Modal
      opened
      onClose={onClose}
      title={aircraft ? "עריכת מטוס" : "מטוס חדש"}
    >
      <form onSubmit={form.onSubmit((values) => mutation.mutate(values))}>
        <Stack>
          <Select
            label="סוג"
            required
            data={(tools.data ?? []).map((tool) => ({
              value: String(tool.id),
              label: tool.name,
            }))}
            {...form.getInputProps("tool_id")}
          />
          <TextInput
            label="מספר זנב"
            required
            maxLength={20}
            dir="ltr"
            {...form.getInputProps("tail_number")}
          />
          <ErrorNote error={mutation.error} />
          <FormButtons
            onCancel={onClose}
            saving={mutation.isPending}
            submitLabel="שמור"
          />
        </Stack>
      </form>
    </Modal>
  );
}

/** Management: the physical aircraft of each tool type, told apart by tail number. */
export function AircraftAdminPage() {
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const [retired, setRetired] = useState(false);
  // "new" for the empty form, an aircraft to edit it.
  const [editing, setEditing] = useState<AircraftOut | "new" | null>(null);

  const list = useQuery({
    queryKey: ["aircraft", { retired }],
    queryFn: () =>
      unwrap(api.GET("/aircraft", { params: { query: { retired } } })),
    enabled: !!me && isManager(me),
  });

  const move = useMutation({
    mutationFn: (aircraft: AircraftOut) =>
      unwrap(
        api.POST(
          aircraft.retired
            ? "/aircraft/{aircraft_id}/restore"
            : "/aircraft/{aircraft_id}/retire",
          {
            params: {
              path: { aircraft_id: aircraft.id },
              query: { version: aircraft.version },
            },
          },
        ),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["aircraft"] }),
  });

  const serviceable = useMutation({
    mutationFn: (aircraft: AircraftOut) =>
      unwrap(
        api.POST("/aircraft/{aircraft_id}/serviceable", {
          params: { path: { aircraft_id: aircraft.id } },
          body: { serviceable: !aircraft.serviceable, version: aircraft.version },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["aircraft"] }),
  });

  if (me && !isManager(me)) return <Navigate to="/" replace />;

  const items = list.data ?? [];

  return (
    <CatalogPage
      icon={<OrbiterPlaneIcon />}
      title="ניהול מטוסים"
      addLabel="מטוס חדש"
      onAdd={() => setEditing("new")}
      retiredLabel="מטוסים שיצאו משימוש"
      retired={retired}
      onRetiredChange={setRetired}
      error={list.error ?? move.error ?? serviceable.error}
      loading={list.isLoading}
      isEmpty={items.length === 0}
      emptyText="אין מטוסים"
      cards={
        <AircraftGroups
          aircraft={items}
          actions={(aircraft) => (
            <Group gap={4} wrap="nowrap">
              {!aircraft.retired && (
                <Button
                  size="compact-xs"
                  variant="light"
                  color={aircraft.serviceable ? "red" : "green"}
                  aria-label={
                    aircraft.serviceable
                      ? `סמן את ${aircraft.tail_number} כלא שמיש`
                      : `סמן את ${aircraft.tail_number} כשמיש`
                  }
                  loading={serviceable.isPending && serviceable.variables?.id === aircraft.id}
                  onClick={() => serviceable.mutate(aircraft)}
                >
                  {aircraft.serviceable ? "לא שמיש" : "שמיש"}
                </Button>
              )}
              <Tooltip label="ערוך">
                <ActionIcon
                  size="sm"
                  variant="subtle"
                  aria-label={`ערוך את ${aircraft.tail_number}`}
                  onClick={() => setEditing(aircraft)}
                >
                  <IconEdit size={15} />
                </ActionIcon>
              </Tooltip>
              <Tooltip label={aircraft.retired ? "החזר לשימוש" : "הוצא משימוש"}>
                <ActionIcon
                  size="sm"
                  variant="subtle"
                  color={aircraft.retired ? "green" : "red"}
                  aria-label={
                    aircraft.retired
                      ? `החזר את ${aircraft.tail_number} לשימוש`
                      : `הוצא את ${aircraft.tail_number} משימוש`
                  }
                  loading={move.isPending && move.variables?.id === aircraft.id}
                  onClick={() => move.mutate(aircraft)}
                >
                  {aircraft.retired ? <IconArchiveOff size={15} /> : <IconArchive size={15} />}
                </ActionIcon>
              </Tooltip>
            </Group>
          )}
        />
      }
    >
      {editing && (
        <AircraftFormModal
          aircraft={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </CatalogPage>
  );
}
