/** Breaking the report's table into lines and pages, apart from the drawing itself. */
import type { Row } from "./fields";

export type Measure = (text: string) => number;

/** The lines of `text` at most `width` wide. A word longer than a line is cut. */
export function wrap(text: string, width: number, measure: Measure): string[] {
  const lines: string[] = [];
  for (const paragraph of text.split("\n")) {
    let line = "";
    for (const word of paragraph.split(/\s+/).filter(Boolean)) {
      const longer = line ? `${line} ${word}` : word;
      if (measure(longer) <= width) {
        line = longer;
        continue;
      }
      if (line) lines.push(line);
      line = "";
      for (const letter of word) {
        if (line && measure(line + letter) > width) {
          lines.push(line);
          line = "";
        }
        line += letter;
      }
    }
    lines.push(line);
  }
  return lines;
}

export interface Block {
  label: string;
  lines: string[];
}

export interface Heights {
  page: number; // the room for rows on one page
  line: number;
  padding: number; // added once to every row
}

/**
 * Pages of table rows. A row moves whole to the next page; only a row longer than a page
 * is split, and keeps its label on each part.
 */
export function paginate(
  rows: Row[],
  heights: Heights,
  split: (value: string) => string[],
): Block[][] {
  const most = Math.floor((heights.page - heights.padding) / heights.line);
  const pages: Block[][] = [[]];
  let used = 0;
  for (const row of rows) {
    const lines = split(row.value);
    for (let start = 0; start < lines.length; start += most) {
      const part = lines.slice(start, start + most);
      const height = part.length * heights.line + heights.padding;
      if (used + height > heights.page) {
        pages.push([]);
        used = 0;
      }
      pages[pages.length - 1]!.push({ label: row.label, lines: part });
      used += height;
    }
  }
  return pages;
}
