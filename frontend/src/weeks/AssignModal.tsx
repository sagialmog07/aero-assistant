import {
  Alert,
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  ScrollArea,
  Stack,
  Text,
  TextInput,
} from "@mantine/core";
import { IconAlertTriangle, IconSearch } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, isProblem, unwrap } from "../api/client";
import { messageFor } from "../api/messages";
import type { components } from "../api/schema";
import { formatDateTime } from "../lib/dates";
import { Candidates } from "./Candidates";
import { useCandidates } from "./candidatesQuery";
import { ErrorNote } from "../layout/ErrorNote";
import { useAllUsers } from "./usersQuery";

type ShiftOut = components["schemas"]["ShiftOut"];
type PositionOut = components["schemas"]["PositionOut"];

const JOB_ROLE: Record<string, string> = { operator: "מפעיל", technician: "טכנאי" };

/** Two-step modal: pick a person, then confirm if there are warnings. */
export function AssignModal({
  shift,
  slot,
  weekStart,
  onClose,
}: {
  shift: ShiftOut;
  slot: PositionOut;
  weekStart: string;
  onClose: () => void;
}) {
  const [confirmState, setConfirmState] = useState<ConfirmState | null>(null);

  if (confirmState) {
    return (
      <ConfirmAssignModal
        shift={shift}
        slot={slot}
        weekStart={weekStart}
        state={confirmState}
        onBack={() => setConfirmState(null)}
        onClose={onClose}
      />
    );
  }

  return (
    <PickPersonModal
      shift={shift}
      slot={slot}
      weekStart={weekStart}
      onNeedsConfirm={setConfirmState}
      onClose={onClose}
    />
  );
}

interface ConfirmState {
  employeeId: number;
  employeeName: string;
  conflicts: components["schemas"]["ConflictOut"][];
  shortBreaks: components["schemas"]["ShortBreakOut"][];
}

function PickPersonModal({
  shift,
  slot,
  weekStart,
  onNeedsConfirm,
  onClose,
}: {
  shift: ShiftOut;
  slot: PositionOut;
  weekStart: string;
  onNeedsConfirm: (state: ConfirmState) => void;
  onClose: () => void;
}) {
  const [search, setSearch] = useState("");
  const [assignError, setAssignError] = useState<Error | null>(null);

  const usersQuery = useAllUsers();
  const found = useCandidates(shift.id, slot.slot_id);

  const queryClient = useQueryClient();
  const assignMutation = useMutation({
    mutationFn: (employeeId: number) =>
      unwrap(
        api.POST("/shifts/{shift_id}/positions/{slot_id}/person", {
          params: { path: { shift_id: shift.id, slot_id: slot.slot_id } },
          body: {
            employee_id: employeeId,
            confirm_unavailable: false,
            confirm_short_break: false,
            worker_agreed: false,
          },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      onClose();
    },
    onError: (error) => {
      if (isProblem(error, "needs_confirmation")) {
        const details = (error as { details?: Record<string, unknown> }).details;
        const conflicts =
          (details?.conflicts as components["schemas"]["ConflictOut"][]) ?? [];
        const shortBreaks =
          (details?.short_breaks as components["schemas"]["ShortBreakOut"][]) ?? [];
        const employee = usersQuery.data?.find(
          (u) => u.employee_id === assignMutation.variables,
        );
        onNeedsConfirm({
          employeeId: assignMutation.variables!,
          employeeName: employee
            ? `${employee.first_name} ${employee.last_name}`
            : "",
          conflicts,
          shortBreaks,
        });
        return;
      }
      setAssignError(error instanceof Error ? error : new Error(String(error)));
    },
  });

  const roleName = `${JOB_ROLE[slot.job_role] ?? slot.job_role} ${slot.position === 1 ? (slot.job_role === "operator" ? "(מנהל משמרת)" : "(מוביל טכני)") : slot.position}`;

  const filtered =
    usersQuery.data?.filter(
      (u) =>
        !u.deactivated &&
        (`${u.first_name} ${u.last_name}`
          .toLowerCase()
          .includes(search.toLowerCase()) ||
          u.username.toLowerCase().includes(search.toLowerCase())),
    ) ?? [];

  const showEveryone = found.off || (found.isError && !found.data);

  return (
    <Modal
      opened
      onClose={onClose}
      title={`שיבוץ ל${roleName}`}
      size="md"
    >
      <Stack>
        <TextInput
          placeholder="חיפוש לפי שם..."
          leftSection={<IconSearch size={16} />}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {found.error && !found.off && <ErrorNote error={found.error} />}
        {found.data && (
          <Candidates
            found={found.data}
            search={search}
            pendingId={assignMutation.isPending ? assignMutation.variables : undefined}
            onPick={(employeeId) => {
              setAssignError(null);
              assignMutation.mutate(employeeId);
            }}
          />
        )}
        {found.isLoading && <Loader size="sm" mx="auto" />}
        {assignError && (
          <Alert color="red" icon={<IconAlertTriangle size={16} />}>
            {messageFor(assignError)}
          </Alert>
        )}
        {/* Without the add-on (or if it failed), choose from everyone, as before. */}
        {showEveryone && usersQuery.isLoading && <Loader size="sm" mx="auto" />}
        {showEveryone && (
        <ScrollArea h={320}>
          <Stack gap={4}>
            {filtered.map((u) => (
              <Button
                key={u.employee_id}
                variant="subtle"
                justify="flex-start"
                fullWidth
                loading={
                  assignMutation.isPending &&
                  assignMutation.variables === u.employee_id
                }
                onClick={() => {
                  setAssignError(null);
                  assignMutation.mutate(u.employee_id);
                }}
              >
                {u.first_name} {u.last_name}
                {u.blocked && (
                  <Badge color="orange" size="xs" ms="xs">
                    חסום
                  </Badge>
                )}
              </Button>
            ))}
            {!usersQuery.isLoading && filtered.length === 0 && (
              <Text c="dimmed" ta="center" size="sm">
                לא נמצאו עובדים
              </Text>
            )}
          </Stack>
        </ScrollArea>
        )}
      </Stack>
    </Modal>
  );
}

function ConfirmAssignModal({
  shift,
  slot,
  weekStart,
  state,
  onBack,
  onClose,
}: {
  shift: ShiftOut;
  slot: PositionOut;
  weekStart: string;
  state: ConfirmState;
  onBack: () => void;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const confirmMutation = useMutation({
    mutationFn: ({
      confirmUnavailable,
      confirmShortBreak,
      workerAgreed,
    }: {
      confirmUnavailable: boolean;
      confirmShortBreak: boolean;
      workerAgreed: boolean;
    }) =>
      unwrap(
        api.POST("/shifts/{shift_id}/positions/{slot_id}/person", {
          params: { path: { shift_id: shift.id, slot_id: slot.slot_id } },
          body: {
            employee_id: state.employeeId,
            confirm_unavailable: confirmUnavailable,
            confirm_short_break: confirmShortBreak,
            worker_agreed: workerAgreed,
          },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      onClose();
    },
  });

  const hasConflicts = state.conflicts.length > 0;
  const hasShortBreaks = state.shortBreaks.length > 0;
  const [workerAgreed, setWorkerAgreed] = useState(false);

  const roleName = `${JOB_ROLE[slot.job_role] ?? slot.job_role} ${slot.position}`;

  return (
    <Modal
      opened
      onClose={onClose}
      title={`אישור שיבוץ — ${state.employeeName}`}
      size="md"
    >
      <Stack>
        <Text size="sm">
          שיבוץ {state.employeeName} ל{roleName} דורש אישור:
        </Text>

        {hasConflicts && (
          <Alert
            color="orange"
            title="אילוצים / היעדרויות"
            icon={<IconAlertTriangle size={16} />}
          >
            <Stack gap={4}>
              {state.conflicts.map((c, i) => (
                <Text key={i} size="sm">
                  {c.kind === "absence" ? "היעדרות" : "אילוץ"} —{" "}
                  {c.reason}: <span dir="ltr">{formatDateTime(c.start_at)} – {formatDateTime(c.end_at)}</span>
                </Text>
              ))}
            </Stack>
          </Alert>
        )}

        {hasShortBreaks && (
          <Alert
            color={state.shortBreaks.some((b) => b.level === "red") ? "red" : "yellow"}
            title="מנוחה קצרה"
            icon={<IconAlertTriangle size={16} />}
          >
            <Stack gap={4}>
              {state.shortBreaks.map((b, i) => (
                <Text key={i} size="sm">
                  {b.minutes} דקות מנוחה בין המשמרות (
                  {b.level === "red" ? "פחות מ-6 שעות" : "פחות מ-12 שעות"})
                </Text>
              ))}
            </Stack>
            <Group mt="xs">
              <input
                type="checkbox"
                id="worker-agreed"
                checked={workerAgreed}
                onChange={(e) => setWorkerAgreed(e.target.checked)}
              />
              <label htmlFor="worker-agreed" style={{ fontSize: "var(--mantine-font-size-sm)" }}>
                העובד הסכים למנוחה הקצרה
              </label>
            </Group>
          </Alert>
        )}

        {confirmMutation.error && (
          <Alert color="red" icon={<IconAlertTriangle size={16} />}>
            {messageFor(confirmMutation.error)}
          </Alert>
        )}

        <Group justify="flex-end">
          <Button variant="default" onClick={onBack}>
            חזרה
          </Button>
          <Button
            color="orange"
            loading={confirmMutation.isPending}
            disabled={hasShortBreaks && !workerAgreed}
            onClick={() =>
              confirmMutation.mutate({
                confirmUnavailable: hasConflicts,
                confirmShortBreak: hasShortBreaks,
                workerAgreed,
              })
            }
          >
            אשרו ושבצו
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
