/**
 * Draws the report on the device and returns it as a PDF. The browser's own text drawing
 * handles Hebrew with numbers and English in it. Nothing is sent anywhere.
 */
import { type Report, rowsOf } from "./fields";
import { type Block, paginate, wrap } from "./layout";
import { pdfOf, type Picture } from "./pdf";

const PAGE = { width: 1240, height: 1754 }; // A4 at 150 dots per inch
const MARGIN = 80;
const LABEL_WIDTH = 320;
const TITLE_HEIGHT = 90;
const LINE = 38;
const PADDING = 14;
const FONT = '"Noto Sans Hebrew", Arial, sans-serif';
const GREY = "#a6a6a6";
const BORDER = "#6f6f6f";

export async function reportPdf(report: Report): Promise<Blob> {
  // The page's font may still be loading; drawing before it arrives would use another.
  await Promise.all([
    document.fonts.load(`400 24px ${FONT}`),
    document.fonts.load(`700 24px ${FONT}`),
  ]).catch(() => undefined);

  const measuring = context(canvas());
  measuring.font = `400 24px ${FONT}`;
  const width = PAGE.width - 2 * MARGIN - LABEL_WIDTH - 2 * PADDING;
  const split = (value: string) => wrap(value, width, (text) => measuring.measureText(text).width);
  const heights = {
    page: PAGE.height - 2 * MARGIN - TITLE_HEIGHT,
    line: LINE,
    padding: 2 * PADDING,
  };
  const pictures = paginate(rowsOf(report), heights, split).map((blocks) =>
    picture(draw(report.title, blocks)),
  );
  return new Blob([pdfOf(pictures)], { type: "application/pdf" });
}

function canvas(): HTMLCanvasElement {
  const made = document.createElement("canvas");
  made.width = PAGE.width;
  made.height = PAGE.height;
  return made;
}

function context(on: HTMLCanvasElement): CanvasRenderingContext2D {
  const found = on.getContext("2d");
  if (!found) throw new Error("this browser cannot draw the report");
  return found;
}

function draw(title: string, blocks: Block[]): HTMLCanvasElement {
  const page = canvas();
  const pen = context(page);
  pen.fillStyle = "#ffffff";
  pen.fillRect(0, 0, PAGE.width, PAGE.height);
  pen.direction = "rtl";
  pen.textBaseline = "middle";
  const full = PAGE.width - 2 * MARGIN;
  const labelLeft = PAGE.width - MARGIN - LABEL_WIDTH;

  const cell = (x: number, y: number, w: number, h: number, fill: string) => {
    pen.fillStyle = fill;
    pen.fillRect(x, y, w, h);
    pen.strokeStyle = BORDER;
    pen.lineWidth = 1.5;
    pen.strokeRect(x, y, w, h);
  };

  let y = MARGIN;
  cell(MARGIN, y, full, TITLE_HEIGHT, GREY);
  pen.fillStyle = "#ffffff";
  pen.font = `700 34px ${FONT}`;
  pen.textAlign = "center";
  pen.fillText(title, PAGE.width / 2, y + TITLE_HEIGHT / 2, full - 2 * PADDING);
  y += TITLE_HEIGHT;

  for (const block of blocks) {
    const height = block.lines.length * LINE + 2 * PADDING;
    cell(MARGIN, y, full - LABEL_WIDTH, height, "#ffffff");
    cell(labelLeft, y, LABEL_WIDTH, height, GREY);
    pen.fillStyle = "#ffffff";
    pen.font = `700 24px ${FONT}`;
    pen.textAlign = "center";
    pen.fillText(block.label, labelLeft + LABEL_WIDTH / 2, y + height / 2, LABEL_WIDTH - PADDING);
    pen.fillStyle = "#111111";
    pen.font = `400 24px ${FONT}`;
    pen.textAlign = "right";
    block.lines.forEach((line, index) => {
      pen.fillText(line, labelLeft - PADDING, y + PADDING + LINE * (index + 0.5));
    });
    y += height;
  }
  return page;
}

function picture(page: HTMLCanvasElement): Picture {
  const encoded = atob(page.toDataURL("image/jpeg", 0.92).split(",")[1] ?? "");
  const jpeg = Uint8Array.from(encoded, (letter) => letter.charCodeAt(0));
  return { jpeg, width: page.width, height: page.height };
}
