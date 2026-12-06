import { Badge, Button, Group, Loader, Modal, Stack, Text } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { roleName } from "./shiftText";

type ShiftOut = components["schemas"]["ShiftOut"];
type FreePerson = components["schemas"]["FreePersonOut"];
type FreePosition = components["schemas"]["FreeForPositionOut"];

/**
 * For a scramble shift: who is free for each empty position. The coordinator rings them,
 * and the one who agrees is assigned here with the usual checks.
 */
export function ScrambleFreeModal({
  shift,
  weekStart,
  onClose,
}: {
  shift: ShiftOut | null;
  weekStart: string;
  onClose: () => void;
}) {
  return (
    <Modal opened={shift !== null} onClose={onClose} title="מי פנוי להזנקה" size="lg">
      {shift && <FreeList shift={shift} weekStart={weekStart} onClose={onClose} />}
    </Modal>
  );
}

function FreeList({
  shift,
  weekStart,
  onClose,
}: {
  shift: ShiftOut;
  weekStart: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  // A person with a short break is assigned only after the coordinator confirms the
  // worker agreed to it.
  const [asked, setAsked] = useState<string | null>(null);

  const free = useQuery({
    queryKey: ["free", shift.id],
    queryFn: () =>
      unwrap(api.GET("/shifts/{shift_id}/free", { params: { path: { shift_id: shift.id } } })),
  });

  const assign = useMutation({
    mutationFn: ({ slot, person }: { slot: FreePosition; person: FreePerson }) =>
      unwrap(
        api.POST("/shifts/{shift_id}/positions/{slot_id}/person", {
          params: { path: { shift_id: shift.id, slot_id: slot.slot_id } },
          body: {
            employee_id: person.employee_id,
            confirm_unavailable: false,
            confirm_short_break: person.short_break,
            worker_agreed: person.short_break,
          },
        }),
      ),
    onSuccess: () => {
      setAsked(null);
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      queryClient.invalidateQueries({ queryKey: ["free", shift.id] });
    },
  });

  const positions = free.data ?? [];

  return (
    <Stack>
      <Text size="sm" c="dimmed">
        אלה מי שמתאימים לעמדה, בלי אילוץ, היעדרות או משמרת חופפת. התקשרו אליהם, ושבצו את מי שהסכים.
      </Text>
      {free.isLoading && <Loader size="sm" />}
      <ErrorNote error={free.error ?? assign.error} />
      {free.data && positions.length === 0 && <Text>כל העמדות במשמרת מאוישות</Text>}
      {positions.map((position) => (
        <Stack key={position.slot_id} gap={4}>
          <Text fw={600} size="sm">
            {roleName(position.job_role, position.position)}
          </Text>
          {position.people.length === 0 && (
            <Text size="sm" c="red">
              אין מי שפנוי לעמדה הזו
            </Text>
          )}
          {position.people.map((person) => {
            const key = `${position.slot_id}-${person.employee_id}`;
            return (
              <Group key={key} justify="space-between" wrap="nowrap" ps="xs">
                <Group gap="xs">
                  <Text size="sm">
                    {person.first_name} {person.last_name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {person.shifts_assigned} מתוך {person.shifts_wanted} משמרות
                  </Text>
                  {person.short_break && (
                    <Badge size="sm" color="yellow" variant="light">
                      מנוחה קצרה
                    </Badge>
                  )}
                </Group>
                {asked === key ? (
                  <Group gap="xs" wrap="nowrap">
                    <Text size="xs">העובד/ת הסכים/ה למנוחה קצרה?</Text>
                    <Button
                      size="compact-sm"
                      loading={assign.isPending}
                      onClick={() => assign.mutate({ slot: position, person })}
                    >
                      כן, שבץ
                    </Button>
                    <Button size="compact-sm" variant="default" onClick={() => setAsked(null)}>
                      ביטול
                    </Button>
                  </Group>
                ) : (
                  <Button
                    size="compact-sm"
                    variant="light"
                    loading={assign.isPending}
                    onClick={() =>
                      person.short_break ? setAsked(key) : assign.mutate({ slot: position, person })
                    }
                  >
                    שבץ
                  </Button>
                )}
              </Group>
            );
          })}
        </Stack>
      ))}
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose}>
          סגור
        </Button>
      </Group>
    </Stack>
  );
}
