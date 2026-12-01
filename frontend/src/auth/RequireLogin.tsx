import { Center, Loader } from "@mantine/core";
import { Navigate, Outlet } from "react-router";

import { isProblem } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { useMe } from "./session";

/** Shows the screens only to a logged-in user who may use the app. */
export function RequireLogin() {
  const me = useMe();
  if (me.isPending) {
    return (
      <Center h="100vh">
        <Loader aria-label="טוען" />
      </Center>
    );
  }
  if (isProblem(me.error, "not_logged_in")) {
    return <Navigate to="/login" replace />;
  }
  if (isProblem(me.error, "password_change_required")) {
    return <Navigate to="/change-password" replace />;
  }
  if (me.isError) {
    return <ErrorNote error={me.error} />;
  }
  return <Outlet />;
}
