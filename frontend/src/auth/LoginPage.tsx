import { Anchor, Button, PasswordInput, Stack, Text, TextInput } from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconLogin2 } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useNavigate } from "react-router";

import { api, unwrap } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { AuthCard } from "./AuthCard";
import { ME } from "./session";

export function LoginPage() {
  const navigate = useNavigate();
  // Set only by `RequireLogin`, to an address inside the app.
  const returnTo = (useLocation().state as { returnTo?: string } | null)?.returnTo ?? "/";
  const queryClient = useQueryClient();
  const form = useForm({ initialValues: { username: "", password: "" } });
  const login = useMutation({
    mutationFn: (values: typeof form.values) =>
      unwrap(api.POST("/auth/login", { body: values })),
    onSuccess: async (answer) => {
      // Someone else may have used this browser: start from nothing.
      queryClient.clear();
      if (answer.must_change_password) {
        navigate("/change-password", { replace: true });
        return;
      }
      await queryClient.invalidateQueries({ queryKey: ME });
      navigate(returnTo, { replace: true });
    },
  });

  return (
    <AuthCard title="התחברות" icon={<IconLogin2 size={24} />}>
      <form onSubmit={form.onSubmit((values) => login.mutate(values))}>
        <Stack>
          <TextInput
            label="שם משתמש"
            autoComplete="username"
            dir="ltr"
            required
            {...form.getInputProps("username")}
          />
          <PasswordInput
            label="סיסמה"
            autoComplete="current-password"
            dir="ltr"
            required
            {...form.getInputProps("password")}
          />
          <ErrorNote error={login.error} />
          <Button type="submit" loading={login.isPending}>
            כניסה
          </Button>
        </Stack>
      </form>
      <Text size="sm" ta="center">
        אין לכם חשבון?{" "}
        <Anchor component={Link} to="/signup">
          הרשמה
        </Anchor>
      </Text>
    </AuthCard>
  );
}
