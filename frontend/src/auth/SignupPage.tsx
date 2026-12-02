import {
  Alert,
  Anchor,
  Button,
  PasswordInput,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconHourglassHigh, IconUserPlus } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router";

import { api, unwrap } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { AuthCard } from "./AuthCard";

export const PASSWORD_RULES = "לפחות 10 תווים, אות גדולה באנגלית (A–Z) וסימן";

export function SignupPage() {
  const form = useForm({
    initialValues: { first_name: "", last_name: "", work_email: "", username: "", password: "" },
  });
  const signup = useMutation({
    mutationFn: (values: typeof form.values) =>
      unwrap(api.POST("/auth/signup", { body: values })),
  });

  if (signup.isSuccess) {
    return (
      <AuthCard title="ההרשמה נשלחה" icon={<IconHourglassHigh size={24} />}>
        <Alert color="green">
          הבקשה ממתינה לאישור מנהל. אחרי האישור אפשר להתחבר עם שם המשתמש והסיסמה שבחרתם.
        </Alert>
        <Anchor component={Link} to="/login" ta="center">
          חזרה להתחברות
        </Anchor>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="הרשמה" icon={<IconUserPlus size={24} />}>
      <form onSubmit={form.onSubmit((values) => signup.mutate(values))}>
        <Stack>
          <SimpleGrid cols={2}>
            <TextInput label="שם פרטי" required {...form.getInputProps("first_name")} />
            <TextInput label="שם משפחה" required {...form.getInputProps("last_name")} />
          </SimpleGrid>
          <TextInput
            label="מייל עבודה"
            type="email"
            dir="ltr"
            required
            {...form.getInputProps("work_email")}
          />
          <TextInput
            label="שם משתמש"
            autoComplete="username"
            dir="ltr"
            required
            {...form.getInputProps("username")}
          />
          <PasswordInput
            label="סיסמה"
            description={PASSWORD_RULES}
            autoComplete="new-password"
            required
            {...form.getInputProps("password")}
          />
          <ErrorNote error={signup.error} />
          <Button type="submit" loading={signup.isPending}>
            שליחת בקשה
          </Button>
        </Stack>
      </form>
      <Text size="sm" ta="center">
        כבר יש לכם חשבון?{" "}
        <Anchor component={Link} to="/login">
          התחברות
        </Anchor>
      </Text>
    </AuthCard>
  );
}
