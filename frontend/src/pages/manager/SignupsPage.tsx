import { Badge, Button, Card, Group, Loader, Modal, Stack, Text, Title } from "@mantine/core";
import { useForm } from "@mantine/form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate } from "react-router";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { isManager, useMe } from "../../auth/session";
import { ErrorNote } from "../../layout/ErrorNote";
import { heldWith, useToolChoices, type Certification } from "../shared/certifications";
import { EmployeeFields } from "./EmployeeFields";

type PendingSignup = components["schemas"]["PendingSignup"];

function ApproveModal({
  signup,
  onClose,
}: {
  signup: PendingSignup;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const tools = useToolChoices();

  const form = useForm({
    initialValues: {
      is_operator: false,
      is_technician: false,
      is_shift_manager: false,
      is_technical_lead: false,
      certifications: [] as Certification[],
      driver_license: "none" as "none" | "regular" | "c1",
      shifts_per_week: 3,
      permission_role: "employee" as "employee" | "manager",
    },
  });

  const mutation = useMutation({
    mutationFn: (values: typeof form.values) =>
      unwrap(
        api.POST("/signups/{account_id}/approve", {
          params: { path: { account_id: signup.account_id } },
          body: { ...values, certifications: heldWith(values.certifications, values) },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["signups"] });
      queryClient.invalidateQueries({ queryKey: ["signup-places"] });
      onClose();
    },
  });

  const rejectMutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/signups/{account_id}/reject", {
          params: { path: { account_id: signup.account_id } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["signups"] });
      queryClient.invalidateQueries({ queryKey: ["signup-places"] });
      onClose();
    },
  });

  return (
    <Modal
      opened
      onClose={onClose}
      title={`אישור הרשמה — ${signup.first_name} ${signup.last_name}`}
      size="lg"
    >
      <form onSubmit={form.onSubmit((v) => mutation.mutate(v))}>
        <Stack>
          <Text size="sm" c="dimmed">
            שם משתמש: {signup.username} · אימייל: {signup.work_email}
          </Text>

          <EmployeeFields form={form} tools={tools} />

          <ErrorNote error={mutation.error ?? rejectMutation.error} />

          <Group justify="space-between">
            <Button
              color="red"
              variant="subtle"
              loading={rejectMutation.isPending}
              onClick={() => rejectMutation.mutate()}
            >
              דחה בקשה
            </Button>
            <Group>
              <Button variant="default" onClick={onClose}>
                ביטול
              </Button>
              <Button type="submit" loading={mutation.isPending}>
                אשר והוסף עובד
              </Button>
            </Group>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}

export function SignupsPage() {
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const [approving, setApproving] = useState<PendingSignup | null>(null);

  const signupsQuery = useQuery({
    queryKey: ["signups"],
    queryFn: () =>
      unwrap(api.GET("/signups", { params: { query: { limit: 50, after_id: undefined } } })),
    enabled: !!me,
  });

  const placesQuery = useQuery({
    queryKey: ["signup-places"],
    queryFn: () => unwrap(api.POST("/auth/signup-places", {})),
    enabled: !!me,
  });

  const addPlacesMutation = useMutation({
    mutationFn: () => unwrap(api.POST("/auth/signup-places", {})),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["signup-places"] }),
  });

  if (me && !isManager(me)) return <Navigate to="/" replace />;

  const signups = signupsQuery.data?.signups ?? [];
  const places = placesQuery.data;

  return (
    <Stack maw={700}>
      <Group justify="space-between">
        <Title order={2}>בקשות הרשמה</Title>
        {places && (
          <Group gap="xs">
            <Text size="sm" c="dimmed">
              {places.used}/{places.limit} מקומות פתוחים
            </Text>
            <Button size="xs" variant="light" onClick={() => addPlacesMutation.mutate()}>
              פתח 10 נוספים
            </Button>
          </Group>
        )}
      </Group>

      <ErrorNote error={signupsQuery.error} />
      {signupsQuery.isLoading && <Loader size="sm" />}

      {signups.length === 0 && !signupsQuery.isLoading && (
        <Text size="sm" c="dimmed">
          אין בקשות ממתינות
        </Text>
      )}

      <Stack gap="sm">
        {signups.map((s) => (
          <Card key={s.account_id} withBorder p="sm">
            <Group justify="space-between">
              <Stack gap={2}>
                <Text fw={600} size="sm">
                  {s.first_name} {s.last_name}
                </Text>
                <Group gap="xs">
                  <Badge size="xs" variant="light">
                    {s.username}
                  </Badge>
                  <Text size="xs" c="dimmed">
                    {s.work_email}
                  </Text>
                </Group>
              </Stack>
              <Button size="sm" onClick={() => setApproving(s)}>
                טפל בבקשה
              </Button>
            </Group>
          </Card>
        ))}
      </Stack>

      {approving && <ApproveModal signup={approving} onClose={() => setApproving(null)} />}
    </Stack>
  );
}
