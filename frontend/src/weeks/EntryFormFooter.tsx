import { ApiProblem } from "../api/client";
import { ErrorNote } from "../layout/ErrorNote";
import { FormButtons } from "../layout/FormButtons";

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

      <FormButtons onCancel={onCancel} saving={saving} submitLabel={isEdit ? "שמור" : "הוסף"} />
    </>
  );
}
