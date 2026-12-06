/** The week's saved drafts: save the roster, compare up to three, apply one, delete. */
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Divider,
  Group,
  Modal,
  SimpleGrid,
  Stack,
  Text,
} from "@mantine/core";
import { IconBookmarks } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { formatDateTime } from "../lib/dates";
import { DraftCard, type Confirmations } from "./DraftCard";
import { draftsKey, useDrafts } from "./draftQuery";
import { usePriorities } from "./priorityQuery";
import { SaveDraftForm } from "./SaveDraft";

type ShiftOut = components["schemas"]["ShiftOut"];
type DraftOut = components["schemas"]["DraftOut"];
type PreviewOut = components["schemas"]["PreviewOut"];

const MOST_COMPARED = 3;

export function DraftsButton({ weekStart, shifts }: { weekStart: string; shifts: ShiftOut[] }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="light" leftSection={<IconBookmarks size={16} />} onClick={() => setOpen(true)}>
        טיוטות
      </Button>
      {open && <DraftsModal weekStart={weekStart} shifts={shifts} onClose={() => setOpen(false)} />}
    </>
  );
}

function DraftsModal({
  weekStart,
  shifts,
  onClose,
}: {
  weekStart: string;
  shifts: ShiftOut[];
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const drafts = useDrafts(weekStart);
  const priorities = usePriorities(weekStart, true);
  const [chosen, setChosen] = useState<number[]>([]);
  const [removing, setRemoving] = useState<number | null>(null);
  const params = { path: { week_start: weekStart } };

  const compare = useMutation({
    mutationFn: (draft_ids: number[]) =>
      unwrap(api.POST("/weeks/{week_start}/drafts/preview", { params, body: { draft_ids } })),
  });

  const apply = useMutation({
    mutationFn: ({ preview, confirmed }: { preview: PreviewOut; confirmed: Confirmations }) =>
      unwrap(
        api.POST("/weeks/{week_start}/drafts/{draft_id}/apply", {
          params: { path: { week_start: weekStart, draft_id: preview.draft_id } },
          body: { fingerprint: preview.fingerprint, ...confirmed },
        }),
      ),
    onSuccess: () => {
      compare.reset();
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      queryClient.invalidateQueries({ queryKey: ["warnings", weekStart] });
    },
  });

  const remove = useMutation({
    mutationFn: (draft_id: number) =>
      unwrap(
        api.DELETE("/weeks/{week_start}/drafts/{draft_id}", {
          params: { path: { week_start: weekStart, draft_id } },
        }),
      ),
    onSuccess: (_, draft_id) => {
      setChosen((ids) => ids.filter((id) => id !== draft_id));
      setRemoving(null);
      compare.reset();
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: draftsKey(weekStart) }),
  });

  function toggle(id: number) {
    compare.reset();
    apply.reset();
    setChosen((ids) => (ids.includes(id) ? ids.filter((other) => other !== id) : [...ids, id]));
  }

  const previews = compare.data?.previews ?? [];

  return (
    <Modal
      opened
      onClose={onClose}
      title="טיוטות שיבוץ"
      size={previews.length > 1 ? `${previews.length * 24}rem` : "md"}
    >
      <Stack>
        <Text size="sm">שמירת הסידור כפי שהוא עכשיו. טיוטות נמחקות כשהשבוע מסתיים.</Text>
        <SaveDraftForm weekStart={weekStart} />
        <Divider />

        <ErrorNote error={drafts.error ?? remove.error} />
        {drafts.data?.drafts.length === 0 && <Text size="sm">אין עדיין טיוטות לשבוע הזה.</Text>}
        {drafts.data?.drafts.map((draft) => (
          <DraftRow
            key={draft.id}
            draft={draft}
            checked={chosen.includes(draft.id)}
            full={chosen.length >= MOST_COMPARED}
            removing={removing === draft.id}
            busy={remove.isPending}
            onToggle={() => toggle(draft.id)}
            onAskRemove={() => setRemoving(draft.id)}
            onRemove={() => remove.mutate(draft.id)}
            onKeep={() => setRemoving(null)}
          />
        ))}

        {(drafts.data?.drafts.length ?? 0) > 0 && (
          <Button
            disabled={chosen.length === 0}
            loading={compare.isPending}
            onClick={() => {
              apply.reset();
              compare.mutate(chosen);
            }}
          >
            {chosen.length > 1 ? "השוואת הטיוטות שנבחרו" : "הצגת הטיוטה שנבחרה"}
          </Button>
        )}

        <ErrorNote error={compare.error ?? apply.error} />
        {apply.data && (
          <Alert color="green">
            הטיוטה הוחלה: {apply.data.added} שיבוצים נוספו, {apply.data.removed} הוסרו.
          </Alert>
        )}
        {previews.length > 0 && (
          <>
            <Text size="sm">מה שיקרה אם יוחל עכשיו. שינויים מהסידור הנוכחי מסומנים בצהוב.</Text>
            <SimpleGrid cols={{ base: 1, md: previews.length }}>
              {previews.map((preview) => (
                <DraftCard
                  key={preview.fingerprint + preview.draft_id}
                  preview={preview}
                  shifts={shifts}
                  priorities={priorities.data?.priorities ?? []}
                  applying={apply.isPending && apply.variables?.preview.draft_id === preview.draft_id}
                  disabled={apply.isPending}
                  onApply={(confirmed) => apply.mutate({ preview, confirmed })}
                />
              ))}
            </SimpleGrid>
          </>
        )}
      </Stack>
    </Modal>
  );
}

function DraftRow({
  draft,
  checked,
  full,
  removing,
  busy,
  onToggle,
  onAskRemove,
  onRemove,
  onKeep,
}: {
  draft: DraftOut;
  checked: boolean;
  full: boolean;
  removing: boolean;
  busy: boolean;
  onToggle: () => void;
  onAskRemove: () => void;
  onRemove: () => void;
  onKeep: () => void;
}) {
  return (
    <Card withBorder padding="sm">
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <Checkbox
          checked={checked}
          disabled={!checked && full}
          onChange={onToggle}
          label={<span dir="auto">{draft.name}</span>}
          description={`${draft.created_by.first_name} ${draft.created_by.last_name}, ${formatDateTime(draft.created_at)}`}
        />
        {removing ? (
          <Group gap="xs" wrap="nowrap">
            <Button size="compact-sm" color="red" loading={busy} onClick={onRemove}>
              למחוק
            </Button>
            <Button size="compact-sm" variant="default" onClick={onKeep}>
              ביטול
            </Button>
          </Group>
        ) : (
          <Button
            size="compact-sm"
            variant="light"
            color="red"
            aria-label={`מחיקת ${draft.name}`}
            onClick={onAskRemove}
          >
            מחיקה
          </Button>
        )}
      </Group>
      {draft.note && (
        <Text size="sm" mt={4} dir="auto" style={{ whiteSpace: "pre-wrap" }}>
          {draft.note}
        </Text>
      )}
    </Card>
  );
}
