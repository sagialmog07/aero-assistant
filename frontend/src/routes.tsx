import { SwapsPage } from "./pages/shared/SwapsPage";
import { Navigate, type RouteObject } from "react-router";

import { ChangePasswordPage } from "./auth/ChangePasswordPage";
import { ConnectAgentPage } from "./auth/ConnectAgentPage";
import { LoginPage } from "./auth/LoginPage";
import { RequireLogin } from "./auth/RequireLogin";
import { SignupPage } from "./auth/SignupPage";
import { Shell } from "./layout/Shell";
import { ApprovalsPage } from "./pages/mine/ApprovalsPage";
import { AuditLogPage } from "./pages/manager/AuditLogPage";
import { LoginRecordsPage } from "./pages/manager/LoginRecordsPage";
import { AircraftLogbookPage } from "./pages/shared/AircraftLogbook";
import { AircraftPage } from "./pages/shared/AircraftPage";
import { IncidentPage } from "./pages/shared/IncidentPage";
import { SortiesPage } from "./pages/shared/SortiesPage";
import { CalendarPage } from "./pages/shared/CalendarPage";
import { ComingSoon } from "./pages/shared/ComingSoon";
import { EmployeeConstraintsPage } from "./pages/manager/EmployeeConstraintsPage";
import { HistoryPage } from "./pages/shared/HistoryPage";
import { HomePage } from "./pages/shared/HomePage";
import { MyShiftsPage } from "./pages/mine/MyShiftsPage";
import { MyWeekPage } from "./pages/mine/MyWeekPage";
import { NotificationsPage } from "./pages/mine/NotificationsPage";
import { ProfilePage } from "./pages/mine/ProfilePage";
import { PublishedRosterPage } from "./pages/shared/PublishedRosterPage";
import { ShiftReportPage } from "./pages/mine/ShiftReportPage";
import { ShiftTypesPage } from "./pages/manager/ShiftTypesPage";
import { SignupsPage } from "./pages/manager/SignupsPage";
import { AircraftAdminPage } from "./pages/manager/AircraftAdminPage";
import { ToolsAndSitesPage } from "./pages/manager/ToolsAndSitesPage";
import { UsersPage } from "./pages/manager/UsersPage";
import { VehiclesPage } from "./pages/shared/VehiclesPage";
import { WeekConstraintsPage } from "./pages/manager/WeekConstraintsPage";
import { WeekDemandPage } from "./pages/manager/WeekDemandPage";
import { WeekPlanPage } from "./pages/manager/WeekPlanPage";
import { WeekRecapPage } from "./pages/manager/WeekRecapPage";

export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  { path: "/signup", element: <SignupPage /> },
  { path: "/change-password", element: <ChangePasswordPage /> },
  {
    element: <RequireLogin />,
    children: [
      // Outside the frame: a single question, reached from another program.
      { path: "connect-agent", element: <ConnectAgentPage /> },
      {
        element: <Shell />,
        children: [
          { index: true, element: <HomePage /> },
          { path: "profile", element: <ProfilePage /> },
          { path: "weeks/:which/plan", element: <WeekPlanPage /> },
          { path: "weeks/:which/demand", element: <WeekDemandPage /> },
          { path: "weeks/:which/recap", element: <WeekRecapPage /> },
          { path: "weeks/:which/constraints", element: <WeekConstraintsPage /> },
          { path: "weeks/:which/constraints/:employeeId", element: <EmployeeConstraintsPage /> },
          { path: "me/weeks/:which", element: <MyWeekPage /> },
          { path: "weeks/:which/roster", element: <PublishedRosterPage /> },
          { path: "weeks/:which/mine", element: <MyShiftsPage /> },
          { path: "swaps", element: <SwapsPage /> },
          { path: "vehicles", element: <VehiclesPage /> },
          { path: "calendar", element: <CalendarPage /> },
          { path: "history", element: <HistoryPage /> },
          { path: "report", element: <ShiftReportPage /> },
          { path: "notifications", element: <NotificationsPage /> },
          { path: "signups", element: <SignupsPage /> },
          { path: "users", element: <UsersPage /> },
          { path: "shift-types", element: <ShiftTypesPage /> },
          { path: "settings/aircraft", element: <AircraftAdminPage /> },
          { path: "sorties", element: <SortiesPage /> },
          { path: "incident", element: <IncidentPage /> },
          { path: "aircraft", element: <AircraftPage /> },
          { path: "aircraft/:aircraftId", element: <AircraftLogbookPage /> },
          { path: "settings/tools-sites", element: <ToolsAndSitesPage /> },
          // The old addresses, kept for bookmarks.
          { path: "tools", element: <Navigate to="/settings/tools-sites?tab=tools" replace /> },
          { path: "sites", element: <Navigate to="/settings/tools-sites?tab=sites" replace /> },
          { path: "audit-log", element: <AuditLogPage /> },
          { path: "login-records", element: <LoginRecordsPage /> },
          { path: "approvals", element: <ApprovalsPage /> },
          { path: "*", element: <ComingSoon /> },
        ],
      },
    ],
  },
];
