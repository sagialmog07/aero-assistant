import {
  Alert,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  NumberInput,
  ScrollArea,
  SegmentedControl,
  Stack,
  Text,
  TextInput,
} from "@mantine/core";
import { IconPlus, IconTrash, IconUserPlus, IconX } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";

import { api, isProblem, unwrap } from "../api/client";
import { messageFor } from "../api/messages";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { useAllUsers } from "./usersQuery";
import { israelDay, toLocalDate } from "./weekDates";

type Duty = components["schemas"]["OfficeDutyOut"];

const ROLE: Record<string, string> = { operator: "מטיס", technician: "טכנאי" };
const DEFAULT_START = "09:00";
const DEFAULT_END = "18:00";
const MAX_PROJECT = 20;

/** Light orange, so that office work is told apart from the shifts (D39). */
const OFFICE_BORDER = "var(--mantine-color-orange-3)";

function useOfficeDuties(weekStart: string) {
  return useQuery({
    queryKey: ["office-duties", weekStart],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/office-duties", { params: { path: { week_start: weekStart } } }),
      ),
  });
}

function dutiesOfDay(duties: Duty[], day: Date): Duty[] {
  const dayStr = toLocalDate(day);
  return duties.filter((duty) => israelDay(duty.start_at) === dayStr);
}

/** "09:00" in Israel, for the form and for the lines. */
function clock(moment: string): string {
  return new Date(moment).toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Jerusalem",
  });
}

function dutyTitle(duty: Duty): ReactNode {
  const project = duty.project_number ? ` · פרויקט ${duty.project_number}` : "";
  return (
    <>
      {ROLE[duty.job_role]} ·{" "}
      <span dir="ltr">
        {clock(duty.start_at)}–{clock(duty.end_at)}
      </span>
      {project}
    </>
  );
}

function useRefresh(weekStart: string) {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: ["office-duties", weekStart] });
}

// The demand page: what the department needs.

export function OfficeDemandDay({ weekStart, day }: { weekStart: string; day: Date }) {
  const query = useOfficeDuties(weekStart);
  const [editing, setEditing] = useState<Duty | "new" | null>(null);
  const [deleting, setDeleting] = useState<Duty | null>(null);
  const refresh = useRefresh(weekStart);
  const remove = useMutation({
    mutationFn: (duty: Duty) =>
      api.DELETE("/office-duties/{duty_id}", {
        params: { path: { duty_id: duty.id }, query: { version: duty.version } },
      }),
    onSuccess: () => {
      refresh();
      setDeleting(null);
    },
  });
  const duties = dutiesOfDay(query.data ?? [], day);

  return (
    <Stack gap="xs" mt="xs" data-testid="office-demand">
      {duties.map((duty) => (
        <Card key={duty.id} withBorder p="xs" style={{ borderColor: OFFICE_BORDER }}>
          <Group justify="space-between" wrap="nowrap">
            <Stack gap={0}>
              <Text size="sm" fw={600}>
                {dutyTitle(duty)}
              </Text>
              <Text size="xs" c="dimmed">
                {duty.headcount} {duty.headcount === 1 ? "איש משרד" : "עובדי משרד"} · שובצו{" "}
                {duty.people.length}
              </Text>
            </Stack>
            <Group gap={4} wrap="nowrap">
              <Button size="compact-xs" variant="subtle" onClick={() => setEditing(duty)}>
                עריכה
              </Button>
              <Button
                size="compact-xs"
                variant="subtle"
                color="red"
                aria-label="מחיקת דרישת משרד"
                onClick={() => setDeleting(duty)}
              >
                <IconTrash size={14} />
              </Button>
            </Group>
          </Group>
        </Card>
      ))}
      <Button
        size="compact-xs"
        variant="light"
        color="orange"
        leftSection={<IconPlus size={14} />}
        onClick={() => setEditing("new")}
        style={{ alignSelf: "flex-start" }}
      >
        דרישת משרד
      </Button>
      {editing !== null && (
        <OfficeDutyForm
          weekStart={weekStart}
          day={day}
          duty={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
      <Modal opened={deleting !== null} onClose={() => setDeleting(null)} title="מחיקת דרישת משרד">
        <Stack>
          <Text size="sm">למחוק את הדרישה? אפשר רק אם אין עליה משובצים.</Text>
          <ErrorNote error={remove.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeleting(null)}>
              חזרה
            </Button>
            <Button
              color="red"
              loading={remove.isPending}
              onClick={() => deleting && remove.mutate(deleting)}
            >
              מחק
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}

function OfficeDutyForm({
  weekStart,
  day,
  duty,
  onClose,
}: {
  weekStart: string;
  day: Date;
  duty: Duty | null;
  onClose: () => void;
}) {
  const [role, setRole] = useState(duty?.job_role ?? "technician");
  const [headcount, setHeadcount] = useState<number | string>(duty?.headcount ?? 1);
  const [project, setProject] = useState(duty?.project_number ?? "");
  const [start, setStart] = useState(duty ? clock(duty.start_at) : DEFAULT_START);
  const [end, setEnd] = useState(duty ? clock(duty.end_at) : DEFAULT_END);
  const refresh = useRefresh(weekStart);

  const save = useMutation({
    mutationFn: () => {
      const dayStr = toLocalDate(day);
      const body = {
        job_role: role as "operator" | "technician",
        headcount: Number(headcount),
        project_number: project.trim() === "" ? null : project.trim(),
        start_at: new Date(`${dayStr}T${start}:00`).toISOString(),
        end_at: new Date(`${dayStr}T${end}:00`).toISOString(),
      };
      return duty
        ? unwrap(
            api.PUT("/office-duties/{duty_id}", {
              params: { path: { duty_id: duty.id } },
              body: { ...body, version: duty.version },
            }),
          )
        : unwrap(api.POST("/office-duties", { body }));
    },
    onSuccess: () => {
      refresh();
      onClose();
    },
  });

  const valid = Number(headcount) >= 1 && start !== "" && end !== "" && end > start;

  return (
    <Modal opened onClose={onClose} title={duty ? "עריכת דרישת משרד" : "דרישת משרד חדשה"}>
      <Stack>
        <SegmentedControl
          value={role}
          onChange={setRole}
          data={[
            { value: "technician", label: "טכנאי" },
            { value: "operator", label: "מטיס" },
          ]}
        />
        <NumberInput label="כמה אנשים" min={1} max={20} allowDecimal={false} value={headcount} onChange={setHeadcount} />
        <TextInput
          label="מספר פרויקט"
          description="לא חובה"
          maxLength={MAX_PROJECT}
          value={project}
          onChange={(event) => setProject(event.target.value)}
        />
        <Group grow>
          <TextInput label="משעה" type="time" value={start} onChange={(e) => setStart(e.target.value)} />
          <TextInput label="עד שעה" type="time" value={end} onChange={(e) => setEnd(e.target.value)} />
        </Group>
        <ErrorNote error={save.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            ביטול
          </Button>
          <Button loading={save.isPending} disabled={!valid} onClick={() => save.mutate()}>
            שמירה
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// The weekly plan: who does it.

export function OfficePlanBox({
  weekStart,
  day,
  readOnly,
}: {
  weekStart: string;
  day: Date;
  readOnly?: boolean;
}) {
  const query = useOfficeDuties(weekStart);
  const [picking, setPicking] = useState<Duty | null>(null);
  const refresh = useRefresh(weekStart);
  const take = useMutation({
    mutationFn: ({ duty, employeeId }: { duty: Duty; employeeId: number }) =>
      unwrap(
        api.DELETE("/office-duties/{duty_id}/people/{employee_id}", {
          params: { path: { duty_id: duty.id, employee_id: employeeId } },
        }),
      ),
    onSuccess: refresh,
  });
  const duties = dutiesOfDay(query.data ?? [], day);
  if (duties.length === 0) return null;

  return (
    <Card withBorder p="sm" mt="xs" style={{ borderColor: OFFICE_BORDER }} data-testid="office-box">
      <Text size="sm" fw={700} mb="xs">
        עובדי משרד
      </Text>
      <Stack gap="xs">
        {duties.map((duty) => (
          <div key={duty.id}>
            <Group gap="xs" justify="space-between" wrap="nowrap">
              <Text size="sm" fw={600}>
                {dutyTitle(duty)}
              </Text>
              <Badge variant="light" color={duty.people.length < duty.headcount ? "red" : "green"}>
                {duty.people.length}/{duty.headcount}
              </Badge>
            </Group>
            <Group gap="xs" mt={4}>
              {duty.people.map((person) => (
                <Badge
                  key={person.employee_id}
                  variant="outline"
                  color="gray"
                  size="lg"
                  rightSection={
                    readOnly ? undefined : (
                      <IconX
                        size={12}
                        role="button"
                        aria-label={`הורדת ${person.name}`}
                        style={{ cursor: "pointer" }}
                        onClick={() => take.mutate({ duty, employeeId: person.employee_id })}
                      />
                    )
                  }
                >
                  {person.name}
                </Badge>
              ))}
              {!readOnly && duty.people.length < duty.headcount && (
                <Button
                  size="compact-xs"
                  variant="light"
                  color="orange"
                  leftSection={<IconUserPlus size={14} />}
                  onClick={() => setPicking(duty)}
                >
                  שבץ
                </Button>
              )}
            </Group>
          </div>
        ))}
      </Stack>
      <ErrorNote error={take.error} />
      {picking && (
        <OfficePickModal weekStart={weekStart} duty={picking} onClose={() => setPicking(null)} />
      )}
    </Card>
  );
}

/** Office work of the days that have any, under the columns (the columns have no day boxes). */
export function OfficeWeek({
  weekStart,
  days,
  readOnly,
}: {
  weekStart: string;
  days: Date[];
  readOnly?: boolean;
}) {
  const query = useOfficeDuties(weekStart);
  if (query.isLoading) return <Loader size="sm" />;
  return (
    <>
      {days.map((day) =>
        dutiesOfDay(query.data ?? [], day).length === 0 ? null : (
          <div key={day.toISOString()}>
            <Text size="sm" fw={600} c="dimmed" mt="md">
              {new Intl.DateTimeFormat("he-IL", { weekday: "long", day: "numeric", month: "long" }).format(day)}
            </Text>
            <OfficePlanBox weekStart={weekStart} day={day} readOnly={readOnly} />
          </div>
        ),
      )}
    </>
  );
}

function OfficePickModal({
  weekStart,
  duty,
  onClose,
}: {
  weekStart: string;
  duty: Duty;
  onClose: () => void;
}) {
  const [search, setSearch] = useState("");
  const [warning, setWarning] = useState<{ employeeId: number; name: string } | null>(null);
  const users = useAllUsers();
  const refresh = useRefresh(weekStart);
  const place = useMutation({
    mutationFn: ({ employeeId, confirm }: { employeeId: number; confirm: boolean }) =>
      unwrap(
        api.POST("/office-duties/{duty_id}/people", {
          params: { path: { duty_id: duty.id } },
          body: { employee_id: employeeId, confirm_unavailable: confirm },
        }),
      ),
    onSuccess: () => {
      refresh();
      onClose();
    },
    onError: (error, variables) => {
      if (isProblem(error, "needs_confirmation")) {
        const user = users.data?.find((u) => u.employee_id === variables.employeeId);
        setWarning({
          employeeId: variables.employeeId,
          name: user ? `${user.first_name} ${user.last_name}` : "",
        });
      }
    },
  });

  const wanted = search.trim().toLowerCase();
  const people =
    users.data?.filter(
      (u) =>
        !u.deactivated &&
        (`${u.first_name} ${u.last_name}`.toLowerCase().includes(wanted) ||
          u.username.toLowerCase().includes(wanted)),
    ) ?? [];
  const here = new Set(duty.people.map((person) => person.employee_id));

  return (
    <Modal opened onClose={onClose} title={<>שיבוץ לדרישת משרד: {dutyTitle(duty)}</>}>
      <Stack>
        {warning && (
          <Alert color="orange" title={`${warning.name} לא פנוי/ה`}>
            <Text size="sm" mb="xs">
              יש לעובד אילוץ או היעדרות מאושרת בשעות האלה. לשבץ בכל זאת?
            </Text>
            <Button
              size="xs"
              color="orange"
              loading={place.isPending}
              onClick={() => place.mutate({ employeeId: warning.employeeId, confirm: true })}
            >
              שבץ בכל זאת
            </Button>
          </Alert>
        )}
        {place.error && !isProblem(place.error, "needs_confirmation") && (
          <Alert color="red">{messageFor(place.error)}</Alert>
        )}
        <TextInput
          placeholder="חיפוש לפי שם..."
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        {users.isLoading && <Loader size="sm" mx="auto" />}
        <ScrollArea h={280}>
          <Stack gap={4}>
            {people
              .filter((u) => !here.has(u.employee_id))
              .map((u) => (
                <Button
                  key={u.employee_id}
                  variant="subtle"
                  justify="flex-start"
                  fullWidth
                  onClick={() => {
                    setWarning(null);
                    place.mutate({ employeeId: u.employee_id, confirm: false });
                  }}
                >
                  {u.first_name} {u.last_name}
                </Button>
              ))}
          </Stack>
        </ScrollArea>
      </Stack>
    </Modal>
  );
}
