import {
  Badge,
  Button,
  Card,
  Checkbox,
  Group,
  Loader,
  Modal,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiProblem, isProblem, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { isManager, useMe } from "../../auth/session";
import { ErrorNote } from "../../layout/ErrorNote";
import { formatDateTime } from "../../lib/dates";
import { roleName } from "../../weeks/shiftText";

type SwapOut = components["schemas"]["SwapOut"];
type PersonOut = components["schemas"]["PersonOut"];

const name = (person: PersonOut) => `${person.first_name} ${person.last_name}`;

/** Open requests to be replaced: ask, volunteer, and (for a manager) choose who replaces. */
export function SwapsPage() {
  const me = useMe();
  const manager = !!me.data && isManager(me.data);
  const queryClient = useQueryClient();
  const swaps = useQuery({
    queryKey: ["swaps"],
    queryFn: () => unwrap(api.GET("/swaps")),
    enabled: !!me.data,
  });
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["swaps"] });
    queryClient.invalidateQueries({ queryKey: ["shifts"] });
    queryClient.invalidateQueries({ queryKey: ["public-shifts"] });
  };
  const volunteer = useMutation({
    mutationFn: ({ swap, join }: { swap: SwapOut; join: boolean }) =>
      unwrap(
        join
          ? api.PUT("/swaps/{request_id}/volunteer", {
              params: { path: { request_id: swap.id } },
            })
          : api.DELETE("/swaps/{request_id}/volunteer", {
              params: { path: { request_id: swap.id } },
            }),
      ),
    onSuccess: refresh,
  });
  const withdraw = useMutation({
    mutationFn: (swap: SwapOut) =>
      unwrap(
        api.DELETE("/swaps/{request_id}", {
          params: { path: { request_id: swap.id } },
        }),
      ),
    onSuccess: refresh,
  });
  const [choosing, setChoosing] = useState<{
    swap: SwapOut;
    person: PersonOut;
  } | null>(null);

  const list = swaps.data ?? [];

  return (
    <Stack maw={800}>
      <Title order={2}>בקשות חילוף</Title>
      <Text size="sm" c="dimmed">
        {manager
          ? "עובדים שביקשו שיחליפו אותם, ומי שהתנדב. בחרו מתנדב כדי להחליף."
          : "עובדים שביקשו חילוף במשמרת שמתאימה לך. אפשר להתנדב, ומנהל יאשר."}
      </Text>
      {swaps.isLoading && <Loader size="sm" />}
      <ErrorNote error={swaps.error ?? volunteer.error ?? withdraw.error} />
      {swaps.data && list.length === 0 && <Text>אין בקשות חילוף פתוחות</Text>}
      {list.map((swap) => (
        <Card key={swap.id} withBorder p="sm">
          <Group justify="space-between" wrap="nowrap" align="flex-start">
            <Stack gap={2}>
              <Group gap="xs">
                <Text fw={600} size="sm">
                  {formatDateTime(swap.report_at)} · {swap.location}
                </Text>
                <Badge size="sm" variant="light">
                  {swap.tool_name}
                </Badge>
                {swap.suggested_me && (
                  <Badge size="sm" color="orange">
                    ביקשו ממך
                  </Badge>
                )}
              </Group>
              <Text size="sm">
                {swap.mine ? "ביקשת" : `${name(swap.requester)} מבקש/ת`} חילוף
                בעמדה: {roleName(swap.job_role, swap.position)}
              </Text>
              {swap.note && (
                <Text size="sm" c="dimmed">
                  {swap.note}
                </Text>
              )}
              {swap.volunteer_count > 0 && (
                <Text size="xs" c="dimmed">
                  {swap.volunteer_count === 1
                    ? "מתנדב/ת אחד/ת"
                    : `${swap.volunteer_count} מתנדבים`}
                  {swap.volunteers.length > 0 &&
                    `: ${swap.volunteers.map(name).join(", ")}`}
                </Text>
              )}
            </Stack>
            <Stack gap={4} align="flex-end">
              {swap.mine && (
                <Button
                  size="compact-sm"
                  variant="default"
                  loading={withdraw.isPending}
                  onClick={() => withdraw.mutate(swap)}
                >
                  בטל בקשה
                </Button>
              )}
              {!swap.mine && swap.can_take && !manager && (
                <Button
                  size="compact-sm"
                  variant={swap.i_volunteered ? "default" : "filled"}
                  loading={volunteer.isPending}
                  onClick={() =>
                    volunteer.mutate({ swap, join: !swap.i_volunteered })
                  }
                >
                  {swap.i_volunteered ? "בטל התנדבות" : "אני יכול/ה להחליף"}
                </Button>
              )}
              {manager &&
                swap.volunteers.map((person) => (
                  <Button
                    key={person.employee_id}
                    size="compact-sm"
                    variant="light"
                    onClick={() => setChoosing({ swap, person })}
                  >
                    {name(person)} יחליף/תחליף
                  </Button>
                ))}
            </Stack>
          </Group>
        </Card>
      ))}
      <ApproveModal
        choice={choosing}
        onClose={() => setChoosing(null)}
        onDone={() => {
          setChoosing(null);
          refresh();
        }}
      />
    </Stack>
  );
}

interface Warnings {
  conflicts: { kind: string; start_at: string; end_at: string }[];
  short_breaks: { minutes: number; level: string }[];
}

function warningsOf(error: unknown): Warnings | null {
  if (!(error instanceof ApiProblem) || !isProblem(error, "needs_confirmation"))
    return null;
  const details = error.details as Partial<Warnings> | undefined;
  return {
    conflicts: details?.conflicts ?? [],
    short_breaks: details?.short_breaks ?? [],
  };
}

/** Swaps the two people. If the volunteer has a constraint or a short break, says so first. */
function ApproveModal({
  choice,
  onClose,
  onDone,
}: {
  choice: { swap: SwapOut; person: PersonOut } | null;
  onClose: () => void;
  onDone: () => void;
}) {
  const [confirmed, setConfirmed] = useState(false);
  const mutation = useMutation({
    mutationFn: (confirm: boolean) =>
      unwrap(
        api.POST("/swaps/{request_id}/approve", {
          params: { path: { request_id: choice!.swap.id } },
          body: {
            employee_id: choice!.person.employee_id,
            confirm_unavailable: confirm,
            confirm_short_break: confirm,
            worker_agreed: confirm,
          },
        }),
      ),
    onSuccess: () => {
      close();
      onDone();
    },
  });
  const warnings = warningsOf(mutation.error);

  function close() {
    setConfirmed(false);
    mutation.reset();
    onClose();
  }

  return (
    <Modal opened={choice !== null} onClose={close} title="אישור חילוף">
      {choice && (
        <Stack>
          <Text size="sm">
            {name(choice.swap.requester)} יוסר/תוסר מהעמדה, ו
            {name(choice.person)} ישובץ/תשובץ במקומו/ה.
          </Text>
          {warnings && (
            <Stack gap={4}>
              {warnings.conflicts.length > 0 && (
                <Text size="sm" c="orange">
                  יש לעובד/ת אילוץ או היעדרות בזמן המשמרת.
                </Text>
              )}
              {warnings.short_breaks.length > 0 && (
                <Text size="sm" c="orange">
                  המנוחה לפני או אחרי המשמרת קצרה מ-12 שעות.
                </Text>
              )}
              <Checkbox
                label="דיברתי עם העובד/ת והוא/היא מסכימ/ה"
                checked={confirmed}
                onChange={(event) => setConfirmed(event.currentTarget.checked)}
              />
            </Stack>
          )}
          {!warnings && <ErrorNote error={mutation.error} />}
          <Group justify="flex-end">
            <Button variant="default" onClick={close}>
              חזרה
            </Button>
            <Button
              loading={mutation.isPending}
              disabled={warnings !== null && !confirmed}
              onClick={() => mutation.mutate(warnings !== null)}
            >
              אשר חילוף
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}
