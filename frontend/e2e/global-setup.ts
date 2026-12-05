/**
 * Seed two test accounts before the E2E suite runs.
 *
 * The manager account must already exist (created via `app.cli create-manager`
 * in CI or by hand locally). This setup creates the worker account via the
 * signup API and approves it using the manager's session.
 */
import { request } from "@playwright/test";

const BASE = process.env.PLAYWRIGHT_BASE_URL ?? "http://localhost:5173";

export const E2E_MANAGER = {
  username: process.env.E2E_MANAGER_USER ?? "e2e_manager",
  password: process.env.E2E_MANAGER_PASS ?? "E2eManager1!",
};

export const E2E_WORKER = {
  username: "e2e_worker",
  password: "E2eWorker1!",
  first_name: "דנה",
  last_name: "לוי",
  work_email: "e2e_worker@example.com",
};

export default async function globalSetup() {
  const ctx = await request.newContext({ baseURL: BASE });

  // Register the worker account (idempotent: ignore 409 conflicts).
  const signupRes = await ctx.post("/api/auth/signup", {
    data: {
      username: E2E_WORKER.username,
      password: E2E_WORKER.password,
      first_name: E2E_WORKER.first_name,
      last_name: E2E_WORKER.last_name,
      work_email: E2E_WORKER.work_email,
      accept_terms: true,
    },
  });
  if (!signupRes.ok() && signupRes.status() !== 409) {
    throw new Error(`Worker signup failed: ${signupRes.status()} ${await signupRes.text()}`);
  }

  // Log in as manager to approve the signup.
  const loginRes = await ctx.post("/api/auth/login", {
    data: { username: E2E_MANAGER.username, password: E2E_MANAGER.password },
  });
  if (!loginRes.ok()) {
    throw new Error(
      `Manager login failed: ${loginRes.status()} ${await loginRes.text()}\n` +
        `Make sure to create the manager first:\n` +
        `  printf "${E2E_MANAGER.username}\\n${E2E_MANAGER.password}\\n${E2E_MANAGER.password}\\n" | uv run python -m app.cli create-manager`,
    );
  }

  // Find the pending signup for the worker and approve it.
  const signupsRes = await ctx.get("/api/signups", {
    params: { limit: 50 },
  });
  if (!signupsRes.ok()) throw new Error(`GET /signups failed: ${signupsRes.status()}`);
  const { signups } = await signupsRes.json();
  const pending = signups.find(
    (s: { username: string }) => s.username === E2E_WORKER.username,
  );
  if (pending) {
    const approveRes = await ctx.post(`/api/signups/${pending.account_id}/approve`, {
      data: {
        is_operator: true,
        is_technician: false,
        is_shift_manager: false,
        is_technical_lead: false,
        // 2C, the first tool the migration creates.
        certifications: [{ tool_id: 1, job_role: "operator" }],
        driver_license: "regular",
        shifts_per_week: 3,
        permission_role: "employee",
      },
    });
    if (!approveRes.ok()) {
      throw new Error(`Approve signup failed: ${approveRes.status()} ${await approveRes.text()}`);
    }
  }
  // If not found in pending, the worker was already approved in a previous run.

  await ctx.dispose();
}
