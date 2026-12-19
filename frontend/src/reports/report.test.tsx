import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeServer, openApp, WORKER } from "../test/render";
import { emptyReport, fileName, rowsOf, shortDate } from "./fields";
import { paginate, wrap } from "./layout";
import { pdfOf } from "./pdf";
import { reportPdf } from "./render";

// The test environment cannot draw; the real drawing is covered by the end-to-end test.
vi.mock("./render", () => ({ reportPdf: vi.fn(async () => new Blob(["%PDF"])) }));

const oneLetterOneUnit = (text: string) => text.length;

afterEach(() => localStorage.clear());

describe("report layout", () => {
  it("keeps the form's rows, with both hours in one", () => {
    const report = { ...emptyReport(), date: "2027-01-09", startTime: "06:00", endTime: "18:00" };
    const rows = rowsOf(report);

    expect(rows).toHaveLength(17);
    expect(rows[0]).toEqual({ label: "תאריך", value: "9.1.27" });
    expect(rows[3]).toEqual({ label: "שעה", value: "שעת התחלה: 06:00\nשעת סיום: 18:00" });
    expect(fileName(report)).toBe("דוח משמרת 9.1.27.pdf");
    expect(shortDate("")).toBe("");
  });

  it("wraps at words and cuts a word longer than a line", () => {
    expect(wrap("aa bb cc", 5, oneLetterOneUnit)).toEqual(["aa bb", "cc"]);
    expect(wrap("abcdefgh", 3, oneLetterOneUnit)).toEqual(["abc", "def", "gh"]);
    expect(wrap("a\n\nb", 9, oneLetterOneUnit)).toEqual(["a", "", "b"]);
    expect(wrap("", 9, oneLetterOneUnit)).toEqual([""]);
  });

  it("moves a row whole to the next page and splits only one longer than a page", () => {
    const split = (value: string) => value.split("\n");
    const pages = paginate(
      [
        { label: "a", value: "1\n2" },
        { label: "b", value: "1\n2" },
        { label: "c", value: "1\n2\n3\n4" },
      ],
      { page: 3, line: 1, padding: 0 },
      split,
    );

    expect(pages.map((page) => page.map((b) => `${b.label}:${b.lines.length}`))).toEqual([
      ["a:2"],
      ["b:2"],
      ["c:3"],
      ["c:1"],
    ]);
  });

  it("writes a PDF whose table of contents points at its objects", () => {
    const page = { jpeg: new Uint8Array([1, 2, 3]), width: 10, height: 10 };
    const text = new TextDecoder("latin1").decode(pdfOf([page, page]));

    expect(text.startsWith("%PDF-1.4")).toBe(true);
    expect(text.trimEnd().endsWith("%%EOF")).toBe(true);
    expect(text).toContain("/Count 2");
    const table = Number(/startxref\n(\d+)/.exec(text)![1]);
    expect(text.slice(table, table + 4)).toBe("xref");
    const offsets = [...text.matchAll(/^(\d{10}) 00000 n /gm)].map((m) => Number(m[1]));
    offsets.forEach((offset, index) => {
      expect(text.slice(offset).startsWith(`${index + 1} 0 obj`)).toBe(true);
    });
  });
});

describe("shift report screen", () => {
  it("keeps a draft, shows the finished report and offers the download, offline", async () => {
    const user = userEvent.setup();
    const sent = fakeServer({ "GET /auth/me": { body: WORKER } });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    URL.createObjectURL = vi.fn(() => "blob:report");
    URL.revokeObjectURL = vi.fn();
    openApp("/report");

    await user.type(await screen.findByLabelText(/^תאריך/), "2027-01-09");
    await user.type(screen.getByLabelText("אתר"), "אתר לדוגמה");
    await user.type(screen.getByLabelText("הנדסה"), "הערה לדוגמה");
    expect(localStorage.getItem(`shift-report-draft:${WORKER.employee_id}`)).toContain(
      "אתר לדוגמה",
    );
    await user.click(screen.getByRole("button", { name: "סיום" }));
    await user.click(screen.getByRole("button", { name: "הורדת הדוח (PDF)" }));

    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(reportPdf).toHaveBeenCalledWith(
      expect.objectContaining({ site: "אתר לדוגמה", engineering: "הערה לדוגמה" }),
    );
    // Nothing about the report goes to the server.
    expect(sent.filter((request) => request.method !== "GET")).toEqual([]);
    click.mockRestore();
  });

  it("finishes and downloads at once with the second button; the first only finishes", async () => {
    const user = userEvent.setup();
    fakeServer({ "GET /auth/me": { body: WORKER } });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    URL.createObjectURL = vi.fn(() => "blob:report");
    URL.revokeObjectURL = vi.fn();
    vi.mocked(reportPdf).mockClear();
    openApp("/report");

    await user.type(await screen.findByLabelText(/^תאריך/), "2027-01-09");
    await user.click(screen.getByRole("button", { name: "סיום" }));
    expect(await screen.findByRole("button", { name: "הורדת הדוח (PDF)" })).toBeInTheDocument();
    expect(reportPdf).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "חזרה לעריכה" }));
    await user.click(screen.getByRole("button", { name: "סיום והורדת PDF" }));

    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    expect(reportPdf).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "הורדת הדוח (PDF)" })).toBeInTheDocument();
    click.mockRestore();
  });

  it("a report without its date is not finished by either button", async () => {
    const user = userEvent.setup();
    fakeServer({ "GET /auth/me": { body: WORKER } });
    vi.mocked(reportPdf).mockClear();
    openApp("/report");

    await user.click(await screen.findByRole("button", { name: "סיום והורדת PDF" }));
    await user.click(screen.getByRole("button", { name: "סיום" }));

    expect(screen.queryByRole("button", { name: "הורדת הדוח (PDF)" })).not.toBeInTheDocument();
    expect(reportPdf).not.toHaveBeenCalled();
  });

  it("removes the draft when logging out", async () => {
    const user = userEvent.setup();
    localStorage.setItem(`shift-report-draft:${WORKER.employee_id}`, '{"site":"x"}');
    fakeServer({
      "GET /auth/me": [{ body: WORKER }, { status: 401, body: { code: "not_logged_in" } }],
      "POST /auth/logout": { status: 204 },
    });
    openApp("/report");

    await user.click(await screen.findByRole("button", { name: "התנתקות" }));

    await waitFor(() => expect(localStorage.length).toBe(0));
  });
});
