import type { RouteObject } from "react-router";

import { ChangePasswordPage } from "./auth/ChangePasswordPage";
import { LoginPage } from "./auth/LoginPage";
import { RequireLogin } from "./auth/RequireLogin";
import { SignupPage } from "./auth/SignupPage";
import { Shell } from "./layout/Shell";
import { CalendarPage } from "./pages/CalendarPage";
import { ComingSoon } from "./pages/ComingSoon";
import { EmployeeConstraintsPage } from "./pages/EmployeeConstraintsPage";
import { HomePage } from "./pages/HomePage";
import { MyWeekPage } from "./pages/MyWeekPage";
import { ProfilePage } from "./pages/ProfilePage";
import { VehiclesPage } from "./pages/VehiclesPage";
import { WeekConstraintsPage } from "./pages/WeekConstraintsPage";
import { WeekDemandPage } from "./pages/WeekDemandPage";
import { WeekPlanPage } from "./pages/WeekPlanPage";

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
          { path: "weeks/:which/plan", element: <WeekPlanPage /> },
          { path: "weeks/next/demand", element: <WeekDemandPage /> },
          { path: "weeks/:which/constraints", element: <WeekConstraintsPage /> },
          { path: "weeks/:which/constraints/:employeeId", element: <EmployeeConstraintsPage /> },
          { path: "me/weeks/:which", element: <MyWeekPage /> },
          { path: "vehicles", element: <VehiclesPage /> },
          { path: "calendar", element: <CalendarPage /> },
          { path: "*", element: <ComingSoon /> },
        ],
      },
    ],
  },
];
