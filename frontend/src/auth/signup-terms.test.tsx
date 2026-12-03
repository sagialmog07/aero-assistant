import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeServer, openApp } from "../test/render";
import { TERMS } from "./terms";

async function fillIn() {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText(/שם פרטי/), "נועה");
  await user.type(screen.getByLabelText(/שם משפחה/), "בר");
  await user.type(screen.getByLabelText(/מייל עבודה/), "noa@example.com");
  await user.type(screen.getByLabelText(/שם משתמש/), "noa");
  await user.type(screen.getByLabelText(/^סיסמה/, { selector: "input" }), "Correct-horse");
  return user;
}

describe("terms of use at sign-up", () => {
  it("does not send a request until they are accepted", async () => {
    fakeServer({ "POST /auth/signup": { status: 201, body: { status: "pending" } } });
    openApp("/signup");
    const user = await fillIn();

    await user.click(screen.getByRole("button", { name: "שליחת בקשה" }));
    expect(await screen.findByText("כדי להירשם צריך לאשר את תנאי השימוש")).toBeInTheDocument();
    expect(screen.queryByText("ההרשמה נשלחה")).toBeNull();

    await user.click(screen.getByRole("checkbox", { name: /תנאי השימוש/ }));
    await user.click(screen.getByRole("button", { name: "שליחת בקשה" }));
    await waitFor(() => expect(screen.getByText("ההרשמה נשלחה")).toBeInTheDocument());
  });

  it("shows the terms, including what must not be written", async () => {
    fakeServer({});
    openApp("/signup");

    await userEvent.click(await screen.findByRole("button", { name: "קריאת תנאי השימוש" }));

    const rule = TERMS.find((term) => term.title === "מידע שאסור לכתוב")!;
    expect(await screen.findByText(rule.text)).toBeInTheDocument();
  });
});
