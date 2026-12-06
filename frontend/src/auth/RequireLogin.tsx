import { Center, Loader } from "@mantine/core";
import { Navigate, Outlet, useLocation } from "react-router";

import { isProblem } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { useMe } from "./session";

/** Shows the screens only to a logged-in user who may use the app. */
export function RequireLogin() {
  const me = useMe();
  const location = useLocation();
  if (me.isPending) {
    return (
      <Center h="100vh">
        <Loader size={96} aria-label="טוען" />
      </Center>
    );
  }
  if (isProblem(me.error, "not_logged_in")) {
    // An agent sent the user here with a request: logging in leads back to it. Other
    // screens are not remembered, as the next person to log in may be someone else.
    const returnTo =
      location.pathname === "/connect-agent" ? `${location.pathname}${location.search}` : null;
    return <Navigate to="/login" replace state={returnTo && { returnTo }} />;
  }
  if (isProblem(me.error, "password_change_required")) {
    return <Navigate to="/change-password" replace />;
  }
  if (me.isError) {
    return <ErrorNote error={me.error} />;
  }
  return <Outlet />;
}
