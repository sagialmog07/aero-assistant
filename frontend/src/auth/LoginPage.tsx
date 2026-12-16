import { useForm } from "@mantine/form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router";

import { api, unwrap } from "../api/client";
import "./login.css";
import { LoginForm } from "./LoginForm";
import { LoginStage } from "./LoginStage";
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
    <LoginStage>
      <LoginForm
        form={form}
        error={login.error}
        loading={login.isPending}
        onSubmit={(values) => login.mutate(values)}
      />
    </LoginStage>
  );
}
