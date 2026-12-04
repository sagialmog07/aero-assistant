import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Checkbox,
  Group,
  Loader,
  Modal,
  NumberInput,
  Select,
  Stack,
  Text,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconEdit, IconUsers } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { isManager, useMe } from "../auth/session";
import { ErrorNote } from "../layout/ErrorNote";
import { MANAGER_SHIFTS_NOTE } from "./managerShifts";

type User = components["schemas"]["User"];

const LICENSE_OPTS = [
  { value: "none", label: "ללא" },
  { value: "regular", label: "רגיל" },
  { value: "c1", label: "C1" },
];

const ROLE_OPTS = [
  { value: "employee", label: "עובד" },
  { value: "manager", label: "מנהל" },
];

function EditUserModal({
  accountId,
  onClose,
}: {
  accountId: number;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();

  const profileQuery = useQuery({
    queryKey: ["user-profile", accountId],
    queryFn: () =>
      unwrap(api.GET("/users/{account_id}", { params: { path: { account_id: accountId } } })),
  });

  const profile = profileQuery.data;

  const form = useForm<{
    first_name: string;
    last_name: string;
    work_email: string;
    is_operator: boolean;
    is_technician: boolean;
    is_shift_manager: boolean;
    is_technical_lead: boolean;
    operator_2c: boolean;
    operator_3b: boolean;
    technician_2c: boolean;
    technician_3b: boolean;
    driver_license: "none" | "regular" | "c1";
    shifts_per_week: number;
    permission_role: "employee" | "manager";
    version: number;
  }>({
    initialValues: {
      first_name: profile?.first_name ?? "",
      last_name: profile?.last_name ?? "",
      work_email: profile?.work_email ?? "",
      is_operator: profile?.is_operator ?? false,
      is_technician: profile?.is_technician ?? false,
      is_shift_manager: profile?.is_shift_manager ?? false,
      is_technical_lead: profile?.is_technical_lead ?? false,
      operator_2c: profile?.operator_2c ?? false,
      operator_3b: profile?.operator_3b ?? false,
      technician_2c: profile?.technician_2c ?? false,
      technician_3b: profile?.technician_3b ?? false,
      driver_license: (profile?.driver_license ?? "none") as "none" | "regular" | "c1",
      shifts_per_week: profile?.shifts_per_week ?? 3,
      permission_role: (profile?.permission_role ?? "employee") as "employee" | "manager",
      version: profile?.version ?? 0,
    },
  });

  // Reinitialize form when profile loads
  const [initialized, setInitialized] = useState(false);
  if (profile && !initialized) {
    form.setValues({
      first_name: profile.first_name,
      last_name: profile.last_name,
      work_email: profile.work_email,
      is_operator: profile.is_operator,
      is_technician: profile.is_technician,
      is_shift_manager: profile.is_shift_manager,
      is_technical_lead: profile.is_technical_lead,
      operator_2c: profile.operator_2c,
      operator_3b: profile.operator_3b,
      technician_2c: profile.technician_2c,
      technician_3b: profile.technician_3b,
      driver_license: profile.driver_license as "none" | "regular" | "c1",
      shifts_per_week: profile.shifts_per_week,
      permission_role: profile.permission_role as "employee" | "manager",
      version: profile.version,
    });
    setInitialized(true);
  }

  const mutation = useMutation({
    mutationFn: (values: typeof form.values) =>
      unwrap(
        api.PUT("/users/{account_id}", {
          params: { path: { account_id: accountId } },
          body: values,
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      queryClient.invalidateQueries({ queryKey: ["user-profile", accountId] });
      onClose();
    },
  });

  const resetMutation = useMutation({
    mutationFn: (pw: string) =>
      unwrap(
        api.POST("/users/{account_id}/reset-password", {
          params: { path: { account_id: accountId } },
          body: { temporary_password: pw },
        }),
      ),
    onSuccess: () => onClose(),
  });

  const [resetPw, setResetPw] = useState("");
  const [showReset, setShowReset] = useState(false);

  return (
    <Modal
      opened
      onClose={onClose}
      title="עריכת משתמש"
      size="lg"
    >
      {profileQuery.isLoading && <Loader size="sm" />}
      {profile && (
        <form onSubmit={form.onSubmit((v) => mutation.mutate(v))}>
          <Stack>
            <Group grow>
              <TextInput label="שם פרטי *" required maxLength={50} {...form.getInputProps("first_name")} />
              <TextInput label="שם משפחה *" required maxLength={50} {...form.getInputProps("last_name")} />
            </Group>
            <TextInput label="אימייל עבודה *" required maxLength={200} {...form.getInputProps("work_email")} />

            <Group>
              <Checkbox label="מפעיל" {...form.getInputProps("is_operator", { type: "checkbox" })} />
              <Checkbox label="טכנאי" {...form.getInputProps("is_technician", { type: "checkbox" })} />
            </Group>

            {form.values.is_operator && (
              <Group gap="xs">
                <Checkbox label="הסמכה 2c" {...form.getInputProps("operator_2c", { type: "checkbox" })} />
                <Checkbox label="הסמכה 3b" {...form.getInputProps("operator_3b", { type: "checkbox" })} />
                <Checkbox label="מנהל משמרת" {...form.getInputProps("is_shift_manager", { type: "checkbox" })} />
              </Group>
            )}

            {form.values.is_technician && (
              <Group gap="xs">
                <Checkbox label="הסמכה 2c" {...form.getInputProps("technician_2c", { type: "checkbox" })} />
                <Checkbox label="הסמכה 3b" {...form.getInputProps("technician_3b", { type: "checkbox" })} />
                <Checkbox label="מוביל טכני" {...form.getInputProps("is_technical_lead", { type: "checkbox" })} />
              </Group>
            )}

            <Group grow>
              <Select label="רישיון נהיגה" data={LICENSE_OPTS} {...form.getInputProps("driver_license")} />
              <NumberInput
                label="משמרות בשבוע"
                description={
                  form.values.permission_role === "manager" ? MANAGER_SHIFTS_NOTE : undefined
                }
                min={0}
                max={7}
                {...form.getInputProps("shifts_per_week")}
              />
              <Select label="תפקיד מערכת" data={ROLE_OPTS} {...form.getInputProps("permission_role")} />
            </Group>

            <ErrorNote error={mutation.error} />

            <Group justify="flex-end">
              <Button variant="default" onClick={onClose}>ביטול</Button>
              <Button type="submit" loading={mutation.isPending}>שמור</Button>
            </Group>

            {/* Password reset section */}
            {showReset ? (
              <Stack gap="xs" pt="xs" style={{ borderTop: "1px solid var(--mantine-color-default-border)" }}>
                <TextInput
                  label="סיסמה זמנית"
                  value={resetPw}
                  onChange={(e) => setResetPw(e.currentTarget.value)}
                  maxLength={100}
                />
                <ErrorNote error={resetMutation.error} />
                <Group justify="flex-end">
                  <Button variant="default" size="xs" onClick={() => setShowReset(false)}>ביטול</Button>
                  <Button
                    size="xs"
                    color="orange"
                    loading={resetMutation.isPending}
                    disabled={!resetPw}
                    onClick={() => resetMutation.mutate(resetPw)}
                  >
                    אפס סיסמה
                  </Button>
                </Group>
              </Stack>
            ) : (
              <Button variant="subtle" size="xs" color="orange" onClick={() => setShowReset(true)}>
                איפוס סיסמה
              </Button>
            )}
          </Stack>
        </form>
      )}
    </Modal>
  );
}

function BlockConfirmModal({
  user,
  onClose,
}: {
  user: User;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();

  const blockMutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/users/{account_id}/block", {
          params: { path: { account_id: user.account_id } },
        }),
      ),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      onClose();
      if (data.upcoming_shifts.length > 0) {
        alert(`הופסקה הגישה. עדיין יש ${data.upcoming_shifts.length} משמרות עתידיות — יש לטפל בהן ידנית.`);
      }
    },
  });

  const deactivateMutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/users/{account_id}/deactivate", {
          params: { path: { account_id: user.account_id } },
        }),
      ),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      onClose();
      if (data.removed_shifts.length > 0) {
        alert(`הוסר מהמערכת. הוסרו ${data.removed_shifts.length} משמרות עתידיות.`);
      }
    },
  });

  return (
    <Modal opened onClose={onClose} title={`פעולות על ${user.first_name} ${user.last_name}`}>
      <Stack>
        <Text size="sm">
          {user.blocked ? "המשתמש חסום. ניתן לבטל חסימה." : "חסימה מונעת גישה לאפליקציה (ניתן לביטול). ביטול פעילות מסיר את העובד מהמערכת לצמיתות."}
        </Text>
        <ErrorNote error={blockMutation.error ?? deactivateMutation.error} />
        <Group justify="flex-end" wrap="wrap">
          <Button variant="default" onClick={onClose}>ביטול</Button>
          {user.blocked ? (
            <Button
              color="green"
              loading={blockMutation.isPending}
              onClick={() => blockMutation.mutate()}
            >
              בטל חסימה
            </Button>
          ) : (
            <>
              <Button
                color="orange"
                loading={blockMutation.isPending}
                onClick={() => blockMutation.mutate()}
              >
                חסום גישה
              </Button>
              <Button
                color="red"
                variant="subtle"
                loading={deactivateMutation.isPending}
                onClick={() => deactivateMutation.mutate()}
              >
                בטל פעילות
              </Button>
            </>
          )}
        </Group>
      </Stack>
    </Modal>
  );
}

function userBadge(u: User) {
  if (u.deactivated) return { color: "gray", label: "מושבת" };
  if (u.blocked) return { color: "red", label: "חסום" };
  if (u.permission_role === "manager") return { color: "blue", label: "מנהל" };
  return null;
}

export function UsersPage() {
  const { data: me } = useMe();
  const [editId, setEditId] = useState<number | null>(null);
  const [blockUser, setBlockUser] = useState<User | null>(null);

  const usersQuery = useQuery({
    queryKey: ["users"],
    queryFn: () =>
      unwrap(api.GET("/users", { params: { query: { limit: 100, after_id: undefined } } })),
    enabled: !!me,
  });

  const queryClient = useQueryClient();
  const reactivateMutation = useMutation({
    mutationFn: (id: number) =>
      unwrap(
        api.POST("/users/{account_id}/reactivate", { params: { path: { account_id: id } } }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["users"] }),
  });

  if (me && !isManager(me)) return <Navigate to="/" replace />;

  const users = usersQuery.data?.users ?? [];

  return (
    <Stack maw={800}>
      <Group gap="xs">
        <IconUsers aria-hidden size={24} color="var(--mantine-color-orange-6)" />
        <Title order={2}>משתמשים</Title>
      </Group>

      <ErrorNote error={usersQuery.error} />
      {usersQuery.isLoading && <Loader size="sm" />}

      <Stack gap="xs">
        {users.map((u) => {
          const badge = userBadge(u);
          return (
            <Card key={u.account_id} withBorder p="sm" opacity={u.deactivated ? 0.6 : 1}>
              <Group justify="space-between" wrap="nowrap">
                <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
                  <Group gap="xs">
                    <Text fw={600} size="sm">
                      {u.first_name} {u.last_name}
                    </Text>
                    {badge && (
                      <Badge size="xs" color={badge.color} variant="light">
                        {badge.label}
                      </Badge>
                    )}
                  </Group>
                  <Text size="xs" c="dimmed">
                    {u.username}
                  </Text>
                </Stack>
                <Group gap={4} wrap="nowrap">
                  {u.deactivated ? (
                    <Button
                      size="compact-xs"
                      color="green"
                      variant="light"
                      loading={reactivateMutation.isPending}
                      onClick={() => reactivateMutation.mutate(u.account_id)}
                    >
                      הפעל מחדש
                    </Button>
                  ) : (
                    <Button
                      size="compact-xs"
                      color={u.blocked ? "green" : "orange"}
                      variant="subtle"
                      onClick={() => setBlockUser(u)}
                    >
                      {u.blocked ? "בטל חסימה" : "חסום / בטל פעילות"}
                    </Button>
                  )}
                  {!u.deactivated && (
                    <Tooltip label="ערוך">
                      <ActionIcon
                        size="sm"
                        variant="subtle"
                        aria-label="ערוך משתמש"
                        onClick={() => setEditId(u.account_id)}
                      >
                        <IconEdit size={15} />
                      </ActionIcon>
                    </Tooltip>
                  )}
                </Group>
              </Group>
            </Card>
          );
        })}
      </Stack>

      {editId !== null && <EditUserModal accountId={editId} onClose={() => setEditId(null)} />}
      {blockUser && <BlockConfirmModal user={blockUser} onClose={() => setBlockUser(null)} />}
    </Stack>
  );
}
