# Reports

The shift report: written on the device and downloaded as a PDF. Nothing is sent to the server.

| File | What it is |
|---|---|
| `draft.ts` | The unfinished report, kept on this device only. |
| `fields.ts` | The rubrics of the department's shift report, in order. |
| `layout.ts` | Breaking the report's table into lines and pages, apart from the drawing. |
| `pdf.ts` | A minimal PDF writer: each page is one JPEG filling an A4 sheet. |
| `render.ts` | Draws the report on the device and returns it as a PDF. |
