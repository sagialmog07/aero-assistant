import {
  Alert,
  Anchor,
  Button,
  Checkbox,
  Modal,
  PasswordInput,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconHourglassHigh, IconUserPlus } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { api, unwrap } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { AuthCard } from "./AuthCard";
import { TERMS } from "./terms";

export const PASSWORD_RULES = "לפחות 10 תווים, אות גדולה באנגלית (A–Z) וסימן";

export function SignupPage() {
  const form = useForm({
    initialValues: {
      first_name: "",
      last_name: "",
      work_email: "",
      username: "",
      password: "",
      accept_terms: false,
    },
    validate: {
      accept_terms: (accepted) => (accepted ? null : "כדי להירשם צריך לאשר את תנאי השימוש"),
    },
  });
  const [termsOpen, setTermsOpen] = useState(false);
  const signup = useMutation({
    // The form refuses to send an unchecked box.
    mutationFn: (values: typeof form.values) =>
      unwrap(api.POST("/auth/signup", { body: { ...values, accept_terms: true } })),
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
            dir="ltr"
            required
            {...form.getInputProps("password")}
          />
          <Anchor component="button" type="button" size="sm" onClick={() => setTermsOpen(true)}>
            קריאת תנאי השימוש
          </Anchor>
          <Checkbox
            label="אני מאשר/ת את תנאי השימוש"
            {...form.getInputProps("accept_terms", { type: "checkbox" })}
          />
          <ErrorNote error={signup.error} />
          <Button type="submit" loading={signup.isPending}>
            שליחת בקשה
          </Button>
        </Stack>
      </form>
      <Modal opened={termsOpen} onClose={() => setTermsOpen(false)} title="תנאי השימוש">
        <Stack gap="sm">
          {TERMS.map((term) => (
            <div key={term.title}>
              <Text size="sm" fw={600}>
                {term.title}
              </Text>
              <Text size="sm">{term.text}</Text>
            </div>
          ))}
          <Button onClick={() => setTermsOpen(false)}>סגירה</Button>
        </Stack>
      </Modal>
      <Text size="sm" ta="center">
        כבר יש לכם חשבון?{" "}
        <Anchor component={Link} to="/login">
          התחברות
        </Anchor>
      </Text>
    </AuthCard>
  );
}
