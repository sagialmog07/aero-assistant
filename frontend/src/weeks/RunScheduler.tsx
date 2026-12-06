import { Alert, Button, Group, Loader, Modal, SimpleGrid, Stack, Text } from "@mantine/core";
import { IconAlertTriangle, IconBolt } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api/client";
import { messageFor } from "../api/messages";
import type { components } from "../api/schema";
import { OptionCard } from "./OptionCard";
import { usePriorities } from "./priorityQuery";
import { RunResult } from "./RunResult";
import { SaveOptionAsDraft } from "./SaveDraft";

type ShiftOut = components["schemas"]["ShiftOut"];
type OptionOut = components["schemas"]["OptionOut"];

export function RunSchedulerButton({ weekStart, shifts }: { weekStart: string; shifts: ShiftOut[] }) {
  const [open, setOpen] = useState(false);

  return (
    <>
      <Button leftSection={<IconBolt size={16} />} variant="filled" onClick={() => setOpen(true)}>
        הרץ שיבוץ
      </Button>
      {/* A new dialog each time: options are computed from the week as it is now. */}
      {open && <OptionsModal weekStart={weekStart} shifts={shifts} onClose={() => setOpen(false)} />}
    </>
  );
}

function OptionsModal({
  weekStart,
  shifts,
  onClose,
}: {
  weekStart: string;
  shifts: ShiftOut[];
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const priorities = usePriorities(weekStart, true);
  const params = { path: { week_start: weekStart } };

  const generate = useMutation({
    mutationFn: () => unwrap(api.POST("/weeks/{week_start}/options", { params })),
  });

  const apply = useMutation({
    mutationFn: ({ seed, fingerprint }: OptionOut) =>
      unwrap(api.POST("/weeks/{week_start}/options/apply", { params, body: { seed, fingerprint } })),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      queryClient.invalidateQueries({ queryKey: ["warnings", weekStart] });
    },
  });

  const found = generate.data;
  const options = found?.options ?? [];
  const wide = !apply.data && options.length > 1;

  // Placements every option has. The others are marked, to compare by eye.
  const key = (p: OptionOut["placements"][number]) => `${p.slot_id}:${p.person.employee_id}`;
  const inAll = new Set(
    options[0]?.placements
      .map(key)
      .filter((k) => options.every((o) => o.placements.some((p) => key(p) === k))),
  );

  function again() {
    apply.reset();
    generate.mutate();
  }

  return (
    <Modal
      opened
      onClose={onClose}
      title="שיבוץ אוטומטי"
      size={wide ? `${options.length * 24}rem` : "md"}
    >
      <Stack>
        {apply.data ? (
          <RunResult result={apply.data} shifts={shifts} onClose={onClose} />
        ) : (
          <>
            {!found && !generate.isPending && (
              <>
                <Text size="sm">
                  יחושבו עד שלוש אפשרויות למילוי העמדות הפנויות. שיבוצים קיימים לא משתנים, ושום
                  דבר לא נשמר עד שמחילים אפשרות.
                </Text>
                <Group justify="flex-end">
                  <Button variant="default" onClick={onClose}>
                    ביטול
                  </Button>
                  <Button leftSection={<IconBolt size={16} />} onClick={again}>
                    חשב אפשרויות
                  </Button>
                </Group>
              </>
            )}
            {generate.isPending && (
              <Group>
                <Loader size="sm" />
                <Text size="sm">מחשב אפשרויות…</Text>
              </Group>
            )}
            {(generate.error || apply.error) && (
              <Alert color="red" icon={<IconAlertTriangle size={16} />}>
                {messageFor(apply.error ?? generate.error)}
              </Alert>
            )}
            {found && found.not_submitted.length > 0 && (
              <Alert color="yellow" title="לא שלחו שבועם" icon={<IconAlertTriangle size={16} />}>
                {found.not_submitted.map((p) => `${p.first_name} ${p.last_name}`).join(", ")}
              </Alert>
            )}
            {found && options.length === 0 && <Text size="sm">אין עמדות פנויות לשיבוץ</Text>}
            {options.length > 0 && (
              <>
                <Text size="sm">
                  {options.length === 1
                    ? "נמצאה אפשרות אחת בלבד."
                    : "שיבוצים שלא מופיעים בכל האפשרויות מסומנים בצהוב."}{" "}
                  מוצגים רק השיבוצים החדשים.
                </Text>
                <SimpleGrid cols={{ base: 1, md: options.length }}>
                  {options.map((option, index) => (
                    <OptionCard
                      key={option.seed}
                      number={index + 1}
                      option={option}
                      shifts={shifts}
                      priorities={priorities.data?.priorities ?? []}
                      isShared={(p) => inAll.has(key(p))}
                      applying={apply.isPending && apply.variables?.seed === option.seed}
                      disabled={apply.isPending}
                      onApply={() => apply.mutate(option)}
                      save={<SaveOptionAsDraft weekStart={weekStart} option={option} />}
                    />
                  ))}
                </SimpleGrid>
              </>
            )}
            {(found || generate.error) && (
              <Group justify="flex-end">
                <Button variant="default" onClick={onClose}>
                  סגור
                </Button>
                <Button variant="light" disabled={apply.isPending} onClick={again}>
                  חשב מחדש
                </Button>
              </Group>
            )}
          </>
        )}
      </Stack>
    </Modal>
  );
}
