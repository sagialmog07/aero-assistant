import {
  Anchor,
  Button,
  Center,
  PasswordInput,
  Stack,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useNavigate } from "react-router";

import { api, unwrap } from "../api/client";
import { SpinningLogo } from "../brand/SpinningLogo";
import { ErrorNote } from "../layout/ErrorNote";
import { ME } from "./session";

export function LoginPage() {
  const navigate = useNavigate();
  // Set only by `RequireLogin`, to an address inside the app.
  const returnTo =
    (useLocation().state as { returnTo?: string } | null)?.returnTo ?? "/";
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
    <Center mih="100vh" p="md" bg="#FFF4EB">
      <Stack align="center" gap="lg" w="100%" maw={360}>
        <SpinningLogo size="clamp(200px, 32vh, 340px)" />
        <Title
          order={1}
          dir="ltr"
          c="#2f3b44"
          style={{
            fontSize: "clamp(28px, 4vw, 40px)",
            letterSpacing: "0.02em",
          }}
        >
          Aero-Assistant
        </Title>
        <form
          onSubmit={form.onSubmit((values) => login.mutate(values))}
          style={{ width: "100%" }}
        >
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
      </Stack>
    </Center>
  );
}
