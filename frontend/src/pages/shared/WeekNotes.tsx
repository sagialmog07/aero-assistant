import { Button, Card, Group, Loader, Stack, Text, Textarea, Title } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";
import { currentWeekStart } from "../../weeks/weekDates";

type Notes = components["schemas"]["WeekNotesOut"];

const LIMIT = 2000;

/**
 * "דגשים לשבוע": the manager's notes for this week, under today on the home screen.
 * A manager writes them in a box; everyone else reads them as text.
 */
export function WeekNotes({ manager }: { manager: boolean }) {
  const week = currentWeekStart();
  const notes = useQuery({
    queryKey: ["week-notes", week],
    queryFn: () =>
      unwrap(api.GET("/weeks/{week_start}/notes", { params: { path: { week_start: week } } })),
  });

  return (
    <Card withBorder radius="md" p="md" component="section" aria-label="דגשים לשבוע">
      <Title order={4} mb="xs">
        דגשים לשבוע
      </Title>
      <ErrorNote error={notes.error} />
      {notes.isLoading && <Loader size="sm" />}
      {notes.data &&
        (manager ? (
          // Keyed by version, so a saved or reloaded text starts the box again.
          <Editor key={notes.data.version} notes={notes.data} />
        ) : notes.data.text ? (
          <Text style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{notes.data.text}</Text>
        ) : (
          <Text c="dimmed">אין דגשים לשבוע זה</Text>
        ))}
    </Card>
  );
}

function Editor({ notes }: { notes: Notes }) {
  const queryClient = useQueryClient();
  const [text, setText] = useState(notes.text);
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.PUT("/weeks/{week_start}/notes", {
          params: { path: { week_start: notes.week_start } },
          body: { text, version: notes.version },
        }),
      ),
    onSuccess: (saved) => queryClient.setQueryData(["week-notes", notes.week_start], saved),
  });

  return (
    <Stack gap="xs">
      <Textarea
        aria-label="דגשים לשבוע"
        placeholder="מה חשוב שכולם יידעו השבוע"
        autosize
        minRows={3}
        maxLength={LIMIT}
        value={text}
        onChange={(event) => setText(event.currentTarget.value)}
      />
      <ErrorNote error={save.error} />
      <Group justify="space-between">
        <Text size="xs" c="dimmed">
          {text.length}/{LIMIT} · העובדים רואים את זה כטקסט במסך הבית
        </Text>
        <Button
          size="compact-sm"
          loading={save.isPending}
          disabled={text === notes.text}
          onClick={() => save.mutate()}
        >
          שמירה
        </Button>
      </Group>
    </Stack>
  );
}
