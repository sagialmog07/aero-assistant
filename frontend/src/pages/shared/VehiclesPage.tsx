import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  NumberInput,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconEdit, IconPlus } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiProblem, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { isManager, useMe } from "../../auth/session";
import { ErrorNote } from "../../layout/ErrorNote";

type VehicleOut = components["schemas"]["VehicleOut"];

const LICENSE: Record<string, string> = {
  regular: "רגיל",
  c1: "C1",
};

function VehicleFormModal({
  opened,
  onClose,
  vehicle,
}: {
  opened: boolean;
  onClose: () => void;
  vehicle?: VehicleOut;
}) {
  const queryClient = useQueryClient();
  const isEdit = vehicle !== undefined;

  const form = useForm({
    initialValues: {
      name: vehicle?.name ?? "",
      plate_number: vehicle?.plate_number ?? "",
      license_required: (vehicle?.license_required ?? "regular") as "regular" | "c1",
      km: vehicle?.km ?? 0,
    },
  });

  const mutation = useMutation({
    mutationFn: (values: typeof form.values) => {
      if (isEdit) {
        return unwrap(
          api.PUT("/vehicles/{vehicle_id}", {
            params: { path: { vehicle_id: vehicle.id } },
            body: {
              name: values.name,
              plate_number: values.plate_number,
              license_required: values.license_required,
              version: vehicle.version,
            },
          }),
        );
      }
      return unwrap(
        api.POST("/vehicles", {
          body: {
            name: values.name,
            plate_number: values.plate_number,
            license_required: values.license_required,
            km: values.km,
          },
        }),
      );
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["vehicles"] });
      onClose();
      form.reset();
    },
  });

  return (
    <Modal opened={opened} onClose={onClose} title={isEdit ? "עריכת רכב" : "רכב חדש"}>
      <form onSubmit={form.onSubmit((v) => mutation.mutate(v))}>
        <Stack>
          <TextInput label="שם *" required maxLength={100} {...form.getInputProps("name")} />
          <TextInput
            label="מספר רישוי *"
            required
            maxLength={20}
            {...form.getInputProps("plate_number")}
          />
          <Stack gap={4}>
            <Text size="sm" fw={500}>רישיון נדרש *</Text>
            <Group>
              {(["regular", "c1"] as const).map((lic) => (
                <Button
                  key={lic}
                  size="xs"
                  variant={form.values.license_required === lic ? "filled" : "default"}
                  onClick={() => form.setFieldValue("license_required", lic)}
                >
                  {LICENSE[lic]}
                </Button>
              ))}
            </Group>
          </Stack>
          {!isEdit && (
            <NumberInput
              label="קילומטראז' התחלתי"
              min={0}
              max={10000000}
              {...form.getInputProps("km")}
            />
          )}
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

function KmModal({
  vehicle,
  onClose,
}: {
  vehicle: VehicleOut;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [km, setKm] = useState<number>(vehicle.km ?? 0);
  const [confirmLower, setConfirmLower] = useState(false);

  const isLower = km < (vehicle.km ?? 0);

  const mutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/vehicles/{vehicle_id}/km", {
          params: { path: { vehicle_id: vehicle.id } },
          body: { km, confirm_lower: confirmLower },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["vehicles"] });
      onClose();
    },
  });

  const lowerError =
    mutation.error instanceof ApiProblem && mutation.error.code === "lower_reading";

  return (
    <Modal opened onClose={onClose} title={`עדכון ק"מ — ${vehicle.name}`}>
      <Stack>
        <Text size="sm" c="dimmed">
          קריאה נוכחית: {vehicle.km?.toLocaleString("he-IL") ?? "—"} ק"מ
        </Text>
        <NumberInput
          label='קריאה חדשה (ק"מ) *'
          required
          min={0}
          max={10000000}
          value={km}
          onChange={(v) => {
            setKm(Number(v));
            setConfirmLower(false);
          }}
        />
        {(isLower || lowerError) && !confirmLower && (
          <Text size="sm" c="red">
            הקריאה נמוכה מהנוכחית. לחצו שוב לאישור.
          </Text>
        )}
        <ErrorNote error={!lowerError ? mutation.error : null} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>ביטול</Button>
          <Button
            loading={mutation.isPending}
            color={isLower && !confirmLower ? "orange" : "blue"}
            onClick={() => {
              if (isLower && !confirmLower) {
                setConfirmLower(true);
              } else {
                mutation.mutate();
              }
            }}
          >
            {isLower && !confirmLower ? "אישור קריאה נמוכה" : 'שלח ק"מ'}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** The vehicles list. `embedded` leaves out the page title, for use inside the aircraft logbook. */
export function VehiclesPage({ embedded = false }: { embedded?: boolean } = {}) {
  const { data: me } = useMe();
  const manager = me ? isManager(me) : false;
  const queryClient = useQueryClient();

  const vehiclesQuery = useQuery({
    queryKey: ["vehicles"],
    queryFn: () =>
      unwrap(api.GET("/vehicles", { params: { query: { limit: 100, after_id: undefined } } })),
    enabled: !!me,
  });

  const pendingQuery = useQuery({
    queryKey: ["km-pending"],
    queryFn: () =>
      unwrap(api.GET("/km-updates/pending", { params: { query: { limit: 50, after_id: undefined } } })),
    enabled: !!me && manager,
  });

  const [addOpen, setAddOpen] = useState(false);
  const [editVehicle, setEditVehicle] = useState<VehicleOut | null>(null);
  const [kmVehicle, setKmVehicle] = useState<VehicleOut | null>(null);
  const [retireTarget, setRetireTarget] = useState<VehicleOut | null>(null);

  const retireMutation = useMutation({
    mutationFn: (v: VehicleOut) =>
      unwrap(
        api.POST("/vehicles/{vehicle_id}/retire", {
          params: { path: { vehicle_id: v.id }, query: { version: v.version } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["vehicles"] });
      setRetireTarget(null);
    },
  });

  const approvePending = useMutation({
    mutationFn: ({ id, version }: { id: number; version: number }) =>
      unwrap(
        api.POST("/km-updates/{update_id}/approve", {
          params: { path: { update_id: id }, query: { version } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["km-pending"] });
      queryClient.invalidateQueries({ queryKey: ["vehicles"] });
    },
  });

  const rejectPending = useMutation({
    mutationFn: ({ id, version }: { id: number; version: number }) =>
      unwrap(
        api.POST("/km-updates/{update_id}/reject", {
          params: { path: { update_id: id }, query: { version } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["km-pending"] }),
  });

  const vehicles = vehiclesQuery.data?.vehicles ?? [];
  const pending = pendingQuery.data?.readings ?? [];

  return (
    <Stack maw={800}>
      <Group justify={embedded ? "flex-end" : "space-between"}>
        {!embedded && <Title order={2}>רכבים</Title>}
        {manager && (
          <Button leftSection={<IconPlus size={16} />} size="sm" onClick={() => setAddOpen(true)}>
            רכב חדש
          </Button>
        )}
      </Group>

      <ErrorNote error={vehiclesQuery.error} />
      {vehiclesQuery.isLoading && <Loader size="sm" />}

      {vehicles.length === 0 && !vehiclesQuery.isLoading && (
        <Text size="sm" c="dimmed">אין רכבים</Text>
      )}

      <Stack gap="sm">
        {vehicles.map((v) => (
          <Card key={v.id} withBorder p="sm">
            <Group justify="space-between" wrap="nowrap">
              <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
                <Group gap="xs">
                  <Text fw={600} size="sm">{v.name}</Text>
                  <Badge size="xs" variant="light" ff="monospace">{v.plate_number}</Badge>
                  <Badge size="xs" variant="dot">{LICENSE[v.license_required]}</Badge>
                </Group>
                <Text size="xs" c="dimmed" ff="monospace">
                  {v.km?.toLocaleString("he-IL") ?? "—"} ק"מ
                  {v.updated_by && ` · עודכן ע"י ${v.updated_by}`}
                </Text>
              </Stack>
              <Group gap={4} wrap="nowrap">
                <Button size="compact-xs" variant="light" onClick={() => setKmVehicle(v)}>
                  עדכן ק"מ
                </Button>
                {manager && (
                  <>
                    <Tooltip label="ערוך">
                      <ActionIcon size="sm" variant="subtle" aria-label="ערוך רכב" onClick={() => setEditVehicle(v)}>
                        <IconEdit size={15} />
                      </ActionIcon>
                    </Tooltip>
                    <Button size="compact-xs" color="red" variant="subtle" onClick={() => setRetireTarget(v)}>
                      הוצא משימוש
                    </Button>
                  </>
                )}
              </Group>
            </Group>
          </Card>
        ))}
      </Stack>

      {/* Manager: pending km readings */}
      {manager && pending.length > 0 && (
        <Stack gap="xs" mt="md">
          <Title order={4}>קריאות ק"מ ממתינות לאישור</Title>
          <Table withTableBorder>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>רכב</Table.Th>
                <Table.Th>עובד</Table.Th>
                <Table.Th>קריאה</Table.Th>
                <Table.Th>נשלח</Table.Th>
                <Table.Th></Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {pending.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td>
                    {r.vehicle_name}
                    {r.lower && <Badge size="xs" color="red" ms="xs">נמוך</Badge>}
                  </Table.Td>
                  <Table.Td>{r.submitted_by}</Table.Td>
                  <Table.Td ff="monospace">{r.km.toLocaleString("he-IL")} ק"מ</Table.Td>
                  <Table.Td>
                    {new Date(r.submitted_at).toLocaleDateString("he-IL")}
                  </Table.Td>
                  <Table.Td>
                    <Group gap={4} wrap="nowrap">
                      <Button
                        size="compact-xs"
                        color="green"
                        loading={approvePending.isPending}
                        onClick={() => approvePending.mutate({ id: r.id, version: r.version })}
                      >
                        אשר
                      </Button>
                      <Button
                        size="compact-xs"
                        color="red"
                        variant="subtle"
                        loading={rejectPending.isPending}
                        onClick={() => rejectPending.mutate({ id: r.id, version: r.version })}
                      >
                        דחה
                      </Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Stack>
      )}

      <VehicleFormModal
        key={editVehicle?.id ?? "new"}
        opened={addOpen || editVehicle !== null}
        onClose={() => { setAddOpen(false); setEditVehicle(null); }}
        vehicle={editVehicle ?? undefined}
      />

      {kmVehicle && (
        <KmModal vehicle={kmVehicle} onClose={() => setKmVehicle(null)} />
      )}

      <Modal
        opened={retireTarget !== null}
        onClose={() => setRetireTarget(null)}
        title="הוצאת רכב משימוש"
      >
        <Stack>
          <Text size="sm">האם להוציא את {retireTarget?.name} משימוש?</Text>
          <ErrorNote error={retireMutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setRetireTarget(null)}>ביטול</Button>
            <Button
              color="red"
              loading={retireMutation.isPending}
              onClick={() => retireTarget && retireMutation.mutate(retireTarget)}
            >
              הוצא משימוש
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
