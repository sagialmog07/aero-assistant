import type { RouteObject } from "react-router";

import { ChangePasswordPage } from "./auth/ChangePasswordPage";
import { LoginPage } from "./auth/LoginPage";
import { RequireLogin } from "./auth/RequireLogin";
import { SignupPage } from "./auth/SignupPage";
import { Shell } from "./layout/Shell";
import { ComingSoon } from "./pages/ComingSoon";
import { HomePage } from "./pages/HomePage";
import { ProfilePage } from "./pages/ProfilePage";

export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  { path: "/signup", element: <SignupPage /> },
  { path: "/change-password", element: <ChangePasswordPage /> },
  {
    element: <RequireLogin />,
    children: [
      {
        element: <Shell />,
        children: [
          { index: true, element: <HomePage /> },
          { path: "profile", element: <ProfilePage /> },
          { path: "*", element: <ComingSoon /> },
        ],
      },
    ],
  },
];
