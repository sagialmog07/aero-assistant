import {
  Alert,
  Button,
  Card,
  Group,
  Modal,
  NumberInput,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  Title,
} from "@mantine/core";
import { IconDownload, IconFileText, IconShare } from "@tabler/icons-react";
import { useRef, useState } from "react";

import { useMe } from "../../auth/session";
import { clearDrafts, loadDraft, saveDraft } from "../../reports/draft";
import {
  emptyReport,
  type Field,
  FIELDS,
  fileName,
  LINE_LIMIT,
  type Report,
  rowsOf,
  TEXT_LIMIT,
} from "../../reports/fields";
import { reportPdf } from "../../reports/render";

/** Writing a shift report and downloading it as a PDF. Everything stays on this device. */
export function ShiftReportPage() {
  const { data: me } = useMe();
  if (!me) return null;
  return <Editor owner={me.employee_id} />;
}

function Editor({ owner }: { owner: number }) {
  const [report, setReport] = useState(() => loadDraft(owner));
  const [finished, setFinished] = useState(false);
  const [confirmNew, setConfirmNew] = useState(false);
  const file = useReportFile(report);
  // Set by "סיום והורדת PDF" just before the form submits, so the browser's checks still run.
  const andDownload = useRef(false);

  const change = (values: Partial<Report>) => {
    const next = { ...report, ...values };
    setReport(next);
    saveDraft(owner, next);
  };

  return (
    <Stack maw={800}>
      <Group justify="space-between">
        <Group gap="xs">
          <IconFileText aria-hidden size={24} color="var(--mantine-color-orange-6)" />
          <Title order={2}>דוח משמרת</Title>
        </Group>
        <Button variant="subtle" size="compact-sm" onClick={() => setConfirmNew(true)}>
          דוח חדש
        </Button>
      </Group>
      <Alert variant="light" color="gray">
        הדוח נשמר רק במכשיר הזה ולא נשלח לשרת. התנתקות מוחקת את הטיוטה.
      </Alert>

      {finished ? (
        <Finished report={report} file={file} onEdit={() => setFinished(false)} />
      ) : (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            setFinished(true);
            if (andDownload.current) void file.download();
            andDownload.current = false;
          }}
        >
          <Stack gap="sm">
            <TextInput
              label="כותרת הדוח"
              required
              maxLength={LINE_LIMIT}
              value={report.title}
              onChange={(event) => change({ title: event.currentTarget.value })}
            />
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              {FIELDS.filter((field) => field.kind !== "text").map((field) => (
                <Input key={field.key} field={field} report={report} change={change} />
              ))}
            </SimpleGrid>
            {FIELDS.filter((field) => field.kind === "text").map((field) => (
              <Input key={field.key} field={field} report={report} change={change} />
            ))}
            <Group grow>
              <Button
                type="submit"
                size="md"
                variant="light"
                onClick={() => {
                  // A blocked "סיום והורדת PDF" before must not download now.
                  andDownload.current = false;
                }}
              >
                סיום
              </Button>
              <Button
                type="submit"
                size="md"
                leftSection={<IconDownload size={16} />}
                onClick={() => {
                  andDownload.current = true;
                }}
              >
                סיום והורדת PDF
              </Button>
            </Group>
          </Stack>
        </form>
      )}

      <Modal opened={confirmNew} onClose={() => setConfirmNew(false)} title="התחלת דוח חדש">
        <Stack>
          <Text size="sm">הטיוטה הנוכחית תימחק. להמשיך?</Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setConfirmNew(false)}>
              ביטול
            </Button>
            <Button
              color="red"
              onClick={() => {
                clearDrafts();
                setReport(emptyReport());
                setFinished(false);
                setConfirmNew(false);
              }}
            >
              מחיקה והתחלה מחדש
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}

function Input({
  field,
  report,
  change,
}: {
  field: Field;
  report: Report;
  change: (values: Partial<Report>) => void;
}) {
  const value = report[field.key];
  const set = (next: string) => change({ [field.key]: next });
  if (field.kind === "text") {
    return (
      <Textarea
        label={field.label}
        autosize
        minRows={2}
        maxLength={TEXT_LIMIT}
        value={value}
        onChange={(event) => set(event.currentTarget.value)}
      />
    );
  }
  if (field.kind === "count") {
    return (
      <NumberInput
        label={field.label}
        min={0}
        max={999}
        allowDecimal={false}
        allowNegative={false}
        clampBehavior="strict"
        value={value === "" ? "" : Number(value)}
        onChange={(next) => set(String(next))}
      />
    );
  }
  return (
    <TextInput
      label={field.label}
      type={field.kind === "line" ? "text" : field.kind}
      required={field.kind === "date"}
      maxLength={LINE_LIMIT}
      value={value}
      onChange={(event) => set(event.currentTarget.value)}
    />
  );
}

type ReportFile = ReturnType<typeof useReportFile>;

/** Making the report's PDF and handing it over: downloaded, or shared from a phone. */
function useReportFile(report: Report) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const canShare = typeof navigator.canShare === "function";

  const make = async (deliver: (blob: Blob) => Promise<void> | void) => {
    setBusy(true);
    setFailed(false);
    try {
      await deliver(await reportPdf(report));
    } catch (error) {
      // Closing the phone's share sheet is not a failure.
      if (!(error instanceof DOMException && error.name === "AbortError")) setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  const save = (blob: Blob) => {
    const address = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = address;
    link.download = fileName(report);
    link.click();
    // Later, because some browsers read the address after the click returns.
    setTimeout(() => URL.revokeObjectURL(address), 10_000);
  };

  const share = async (blob: Blob) => {
    const files = [new File([blob], fileName(report), { type: "application/pdf" })];
    if (navigator.canShare({ files })) await navigator.share({ files });
    else save(blob);
  };

  return {
    busy,
    failed,
    canShare,
    download: () => make(save),
    share: () => make(share),
  };
}

function Finished({
  report,
  file,
  onEdit,
}: {
  report: Report;
  file: ReportFile;
  onEdit: () => void;
}) {
  return (
    <Stack>
      <Card withBorder p="sm">
        <Text fw={700} ta="center" mb="xs">
          {report.title}
        </Text>
        <Table withTableBorder withColumnBorders>
          <Table.Tbody>
            {rowsOf(report).map((row) => (
              <Table.Tr key={row.label}>
                <Table.Th w={180}>{row.label}</Table.Th>
                <Table.Td style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
                  {row.value}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Card>
      {file.failed && (
        <Alert color="red" variant="light">
          לא הצלחנו ליצור את הקובץ. נסו שוב.
        </Alert>
      )}
      <Group>
        <Button
          leftSection={<IconDownload size={16} />}
          loading={file.busy}
          onClick={() => void file.download()}
        >
          הורדת הדוח (PDF)
        </Button>
        {file.canShare && (
          <Button
            variant="light"
            leftSection={<IconShare size={16} />}
            disabled={file.busy}
            onClick={() => void file.share()}
          >
            שיתוף
          </Button>
        )}
        <Button variant="default" onClick={onEdit}>
          חזרה לעריכה
        </Button>
      </Group>
    </Stack>
  );
}
