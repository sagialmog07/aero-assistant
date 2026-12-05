import { Button, PasswordInput, Stack, Text } from "@mantine/core";
import { useForm } from "@mantine/form";
import { IconLockCog } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";

import { api, unwrap } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { AuthCard } from "./AuthCard";
import { ME } from "./session";
import { PASSWORD_RULES } from "./SignupPage";

/** Also where a temporary or old password leads: nothing else works until it is replaced. */
export function ChangePasswordPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const form = useForm({
    initialValues: { current_password: "", new_password: "", repeat: "" },
    validate: {
      repeat: (value, values) => (value === values.new_password ? null : "הסיסמאות לא זהות"),
    },
  });
  const change = useMutation({
    mutationFn: ({ current_password, new_password }: typeof form.values) =>
      unwrap(api.POST("/auth/change-password", { body: { current_password, new_password } })),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ME });
      navigate("/", { replace: true });
    },
  });

  return (
    <AuthCard title="החלפת סיסמה" icon={<IconLockCog size={24} />}>
      <Text size="sm" c="dimmed">
        מחליפים סיסמה לפחות פעם בחצי שנה. שאר המכשירים שלכם יתנתקו. המכשיר הזה יישאר מחובר.
      </Text>
      <form onSubmit={form.onSubmit((values) => change.mutate(values))}>
        <Stack>
          <PasswordInput
            label="סיסמה נוכחית"
            autoComplete="current-password"
            dir="ltr"
            required
            {...form.getInputProps("current_password")}
          />
          <PasswordInput
            label="סיסמה חדשה"
            description={PASSWORD_RULES}
            autoComplete="new-password"
            dir="ltr"
            required
            {...form.getInputProps("new_password")}
          />
          <PasswordInput
            label="הסיסמה החדשה שוב"
            autoComplete="new-password"
            dir="ltr"
            required
            {...form.getInputProps("repeat")}
          />
          <ErrorNote error={change.error} />
          <Button type="submit" loading={change.isPending}>
            שמירה
          </Button>
        </Stack>
      </form>
    </AuthCard>
  );
}
