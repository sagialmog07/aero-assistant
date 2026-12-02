/**
 * The unfinished report is kept on this device only, so that closing the app does not lose
 * it. It is never sent to the server, and logging out removes it.
 */
import { emptyReport, type Report } from "./fields";

const PREFIX = "shift-report-draft:";

export function loadDraft(owner: number): Report {
  try {
    const stored = localStorage.getItem(PREFIX + owner);
    if (stored) return { ...emptyReport(), ...(JSON.parse(stored) as Partial<Report>) };
  } catch {
    // Storage may be unavailable (private window): start empty.
  }
  return emptyReport();
}

export function saveDraft(owner: number, report: Report): void {
  try {
    localStorage.setItem(PREFIX + owner, JSON.stringify(report));
  } catch {
    // The report still works, it only will not survive closing the app.
  }
}

export function clearDrafts(): void {
  try {
    Object.keys(localStorage)
      .filter((key) => key.startsWith(PREFIX))
      .forEach((key) => localStorage.removeItem(key));
  } catch {
    // Nothing stored, nothing to clear.
  }
}
