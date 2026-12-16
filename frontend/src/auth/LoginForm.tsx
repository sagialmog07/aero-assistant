import { Button, PasswordInput, TextInput } from "@mantine/core";
import type { UseFormReturnType } from "@mantine/form";
import { IconLock, IconUser } from "@tabler/icons-react";
import type { ReactNode } from "react";

import { ErrorNote } from "../layout/ErrorNote";

export type LoginValues = { username: string; password: string };

const classNames = { label: "login-label", input: "login-input", section: "login-section" };

/**
 * The login form. The three `data-row` parts appear one after the other while the screen
 * comes in; the form itself works from the first moment, so autofill and a quick typist
 * are never held up.
 */
export function LoginForm({
  form,
  error,
  loading,
  onSubmit,
}: {
  form: UseFormReturnType<LoginValues>;
  error: unknown;
  loading: boolean;
  onSubmit: (values: LoginValues) => void;
}): ReactNode {
  return (
    <form className="login-form" onSubmit={form.onSubmit(onSubmit)}>
      <div className="login-fields">
        <div data-row="0">
          <TextInput
            label="שם משתמש"
            autoComplete="username"
            dir="ltr"
            required
            withAsterisk={false}
            leftSection={<IconUser stroke={1.8} />}
            classNames={classNames}
            {...form.getInputProps("username")}
          />
        </div>
        <div data-row="1">
          <PasswordInput
            label="סיסמה"
            autoComplete="current-password"
            dir="ltr"
            required
            withAsterisk={false}
            leftSection={<IconLock stroke={1.8} />}
            classNames={{ ...classNames, visibilityToggle: "login-toggle" }}
            {...form.getInputProps("password")}
          />
        </div>
      </div>
      <ErrorNote error={error} />
      <div data-row="2">
        <Button type="submit" fullWidth className="login-submit" loading={loading}>
          כניסה
        </Button>
      </div>
    </form>
  );
}
