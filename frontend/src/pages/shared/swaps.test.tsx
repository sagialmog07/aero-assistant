import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { describe as sentence } from "../../notifications/describe";
import { fakeServer, MANAGER, openApp, WORKER } from "../../test/render";

const REQUEST = {
  id: 7,
  shift_id: 30,
  tool_name: "2C",
  tool_color: "#00aaff",
  location: "מגן",
  report_at: "2027-01-12T08:00:00+02:00",
  end_at: "2027-01-12T16:00:00+02:00",
  job_role: "operator",
  position: 1,
  requester: { employee_id: 5, first_name: "נועה", last_name: "לוי" },
  note: "אירוע משפחתי",
  created_at: "2027-01-04T12:00:00+02:00",
  mine: false,
  suggested_me: false,
  can_take: true,
  i_volunteered: false,
  volunteer_count: 0,
  volunteers: [],
};

describe("swap requests", () => {
  it("lets a worker volunteer for a request they could take", async () => {
    const sent = fakeServer({
      "GET /auth/me": { body: WORKER },
      "GET /swaps": [
        { body: [REQUEST] },
        { body: [{ ...REQUEST, i_volunteered: true }] },
      ],
      "PUT /swaps/7/volunteer": { status: 204 },
    });
    openApp("/swaps");

    expect(await screen.findByText("אירוע משפחתי")).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: "אני יכול/ה להחליף" }),
    );

    expect(
      await screen.findByRole("button", { name: "בטל התנדבות" }),
    ).toBeInTheDocument();
    expect(
      sent.some(
        (call) => call.method === "PUT" && call.path === "/swaps/7/volunteer",
      ),
    ).toBe(true);
  });

  it("offers a manager each volunteer, and asks to confirm a warning before swapping", async () => {
    const volunteer = { employee_id: 8, first_name: "אביב", last_name: "כהן" };
    const sent = fakeServer({
      "GET /auth/me": { body: MANAGER },
      "GET /swaps": {
        body: [{ ...REQUEST, volunteer_count: 1, volunteers: [volunteer] }],
      },
      "POST /swaps/7/approve": [
        {
          status: 409,
          body: {
            code: "needs_confirmation",
            details: { conflicts: [{}], short_breaks: [] },
          },
        },
        { status: 204 },
      ],
    });
    openApp("/swaps");

    await userEvent.click(
      await screen.findByRole("button", { name: /אביב כהן יחליף/ }),
    );
    await userEvent.click(
      await screen.findByRole("button", { name: "אשר חילוף" }),
    );
    expect(await screen.findByText(/יש לעובד\/ת אילוץ/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "אשר חילוף" })).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(screen.getByRole("button", { name: "אשר חילוף" }));

    const approvals = sent.filter((call) => call.path === "/swaps/7/approve");
    expect(approvals.map((call) => call.body)).toEqual([
      {
        employee_id: 8,
        confirm_unavailable: false,
        confirm_short_break: false,
        worker_agreed: false,
      },
      {
        employee_id: 8,
        confirm_unavailable: true,
        confirm_short_break: true,
        worker_agreed: true,
      },
    ]);
  });

  it("tells a worker whose position was asked about, in a sentence of its own", () => {
    const params = {
      location: "מגן",
      report_at: "2026-12-15T13:00:00+02:00",
      end_at: "2026-12-15T20:30:00+02:00",
      tool_name: "2C",
    };

    expect(sentence("swap_requested", params).text).toContain("מבקשים חילוף");
    expect(sentence("swap_suggested", params).text).toContain(
      "ביקשו ממך להחליף",
    );
    expect(
      sentence("swap_approved", { ...params, as: "replacement" }).text,
    ).toContain("אתם מחליפים");
    expect(sentence("swap_requested", params).to).toBe("/swaps");
  });
});
