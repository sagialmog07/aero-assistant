import { Badge, Button, Card, Group, SimpleGrid, Stack, Text, Title } from "@mantine/core";
import { IconDevices, IconUserCircle } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";

import { api, unwrap } from "../../api/client";
import { useMe } from "../../auth/session";
import type { components } from "../../api/schema";
import { formatDateTime } from "../../lib/dates";
import { ErrorNote } from "../../layout/ErrorNote";
import { ConnectedAgents } from "./ConnectedAgents";

type Profile = components["schemas"]["ProfileOut"];

const DEVICES = ["devices"] as const;

const LICENSES: Record<Profile["driver_license"], string> = {
  regular: "רגיל",
  c1: "C1",
  none: "ללא",
};

function roles(profile: Profile): string {
  const found = [];
  if (profile.is_operator) found.push("מפעיל");
  if (profile.is_technician) found.push("טכנאי");
  return found.join(", ") || "ללא";
}

function certifications(profile: Profile): string[] {
  const found = [];
  for (const { job_role, tool_name } of profile.certifications) {
    found.push(`${job_role === "operator" ? "מפעיל" : "טכנאי"} ${tool_name}`);
  }
  if (profile.is_shift_manager) found.push("מנהל משמרת");
  if (profile.is_technical_lead) found.push("מוביל טכני");
  return found;
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text>{children}</Text>
    </div>
  );
}

export function ProfilePage() {
  const { data: me } = useMe();
  const profile = useQuery({
    queryKey: ["profile"],
    queryFn: () => unwrap(api.GET("/me/profile")),
  });

  return (
    <Stack maw={800}>
      <Group gap="xs">
        <IconUserCircle aria-hidden size={24} color="var(--mantine-color-orange-6)" />
        <Title order={2}>הפרופיל שלי</Title>
      </Group>
      <ErrorNote error={profile.error} />
      {profile.data && (
        <Card withBorder>
          <SimpleGrid cols={{ base: 1, xs: 2 }}>
            <Field label="שם">
              {profile.data.first_name} {profile.data.last_name}
            </Field>
            <Field label="מייל עבודה">
              <span dir="ltr">{profile.data.work_email}</span>
            </Field>
            <Field label="תפקיד">{roles(profile.data)}</Field>
            <Field label="הרשאה">
              {profile.data.permission_role === "manager" ? "מנהל" : "עובד"}
            </Field>
            <Field label="רישיון נהיגה">{LICENSES[profile.data.driver_license]}</Field>
            <Field label="משמרות בשבוע לפי החוזה">
              {profile.data.permission_role === "manager"
                ? "ללא חוזה (מנהל כללי)"
                : profile.data.shifts_per_week}
            </Field>
          </SimpleGrid>
          <Text size="xs" c="dimmed" mt="md">
            הסמכות
          </Text>
          <Group gap="xs" mt={4}>
            {certifications(profile.data).map((name) => (
              <Badge key={name} variant="light">
                {name}
              </Badge>
            ))}
            {certifications(profile.data).length === 0 && <Text>ללא</Text>}
          </Group>
          <Text size="sm" c="dimmed" mt="md">
            רק מנהל יכול לשנות את הפרטים.
          </Text>
        </Card>
      )}
      <Button component={Link} viewTransition to="/change-password" variant="light" w="fit-content">
        החלפת סיסמה
      </Button>
      <MyDevices />
      {me?.agents_enabled && <ConnectedAgents />}
    </Stack>
  );
}

function MyDevices() {
  const queryClient = useQueryClient();
  const devices = useQuery({
    queryKey: DEVICES,
    queryFn: () => unwrap(api.GET("/auth/devices")),
  });
  const logOut = useMutation({
    mutationFn: (deviceId: number) =>
      unwrap(
        api.POST("/auth/devices/{device_id}/logout", {
          params: { path: { device_id: deviceId } },
        }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: DEVICES }),
  });

  return (
    <Stack gap="xs">
      <Group gap="xs">
        <IconDevices aria-hidden size={20} color="var(--mantine-color-orange-6)" />
        <Title order={3}>המכשירים שלי</Title>
      </Group>
      <Text size="sm" c="dimmed">
        מכשיר שאבד או שאתם לא מזהים? נתקו אותו.
      </Text>
      <ErrorNote error={devices.error ?? logOut.error} />
      {devices.data?.map((device) => (
        <Card key={device.id} withBorder padding="sm">
          <Group justify="space-between" wrap="nowrap">
            <div>
              <Text fw={500}>
                {device.browser ?? "דפדפן לא מזוהה"} · {device.system ?? "מערכת לא מזוהה"}
              </Text>
              <Text size="sm" c="dimmed">
                התחברות: {formatDateTime(device.logged_in_at)}
              </Text>
              <Text size="sm" c="dimmed">
                שימוש אחרון: {formatDateTime(device.last_used_at)}
              </Text>
            </div>
            {device.this_device ? (
              <Badge color="green" variant="light">
                המכשיר הזה
              </Badge>
            ) : (
              <Button
                size="compact-sm"
                variant="light"
                color="red"
                loading={logOut.isPending && logOut.variables === device.id}
                onClick={() => logOut.mutate(device.id)}
              >
                ניתוק
              </Button>
            )}
          </Group>
        </Card>
      ))}
    </Stack>
  );
}
