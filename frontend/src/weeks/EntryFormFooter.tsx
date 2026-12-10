import { Button, Group } from "@mantine/core";

import { ApiProblem } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";

interface Props {
  error: Error | null;
  isEdit: boolean;
  saving: boolean;
  onCancel: () => void;
}

/** The end of the constraint and preference forms: what went wrong, cancel and save. */
export function EntryFormFooter({ error, isEdit, saving, onCancel }: Props) {
  const stale = error instanceof ApiProblem && error.code === "stale_data";
  return (
    <>
      {stale ? (
        <ErrorNote error={new Error("הנתונים השתנו בינתיים. סגרו, רעננו ונסו שוב.")} />
      ) : (
        <ErrorNote error={error} />
      )}

      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          ביטול
        </Button>
        <Button type="submit" loading={saving}>
          {isEdit ? "שמור" : "הוסף"}
        </Button>
      </Group>
    </>
  );
}
