import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  Stack,
  Text,
  Title,
  Tooltip,
} from "@mantine/core";
import { IconSend, IconUserMinus, IconX } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, Navigate, useParams } from "react-router";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";
import { useMe } from "../../auth/session";
import { AssignModal } from "../../weeks/AssignModal";
import { CancelBadge, CancelledName, CancelShiftModal, HideShiftModal } from "../../weeks/Cancellation";
import { DraftsButton } from "../../weeks/Drafts";
import { NoVehicleBadge } from "../../weeks/NoVehicleBadge";
import { DraftActions, DraftBadge } from "../../weeks/DraftShift";
import { ScrambleBadge } from "../../weeks/ScrambleBadge";
import { ScrambleFreeModal } from "../../weeks/ScrambleFree";
import { SequenceBadge } from "../../weeks/SequenceBadge";
import { LodgingBadge, LodgingToggle } from "../../weeks/LodgingControls";
import { PrioritiesPanel } from "../../weeks/Priorities";
import { PublicationVersionsButton } from "../../weeks/PublicationVersions";
import { RunSchedulerButton } from "../../weeks/RunScheduler";
import { useShortfalls } from "../../weeks/shortfallQuery";
import { ShiftColumns } from "../../weeks/ShiftColumns";
import { ShortfallPanel } from "../../weeks/Shortfalls";
import { WarningsPanel } from "../../weeks/WarningsPanel";
import { WeekNav } from "../../weeks/WeekNav";
import { useWeekView } from "../../weeks/weekView";
import { WeekViewSwitch } from "../../weeks/WeekViewSwitch";
import { formatDayHeader, formatWeekRange, isPastWeek, israelDay, toLocalDate, weekDays, weekFrom, weekSegment } from "../../weeks/weekDates";
import { formatTime, roleName } from "../../weeks/shiftText";
import { OfficePlanBox, OfficeWeek } from "../../weeks/OfficeDuties";

type ShiftOut = components["schemas"]["ShiftOut"];
type PositionOut = components["schemas"]["PositionOut"];

export function WeekPlanPage() {
  const me = useMe();
  const { which } = useParams<{ which: string }>();
  const weekStart = weekFrom(which, "current");
  const past = isPastWeek(weekStart);
  const [view, setView] = useWeekView();
  const queryClient = useQueryClient();

  const shiftsQuery = useQuery({
    queryKey: ["shifts", weekStart],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/shifts", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    enabled: !!me.data,
  });

  const warningsQuery = useQuery({
    queryKey: ["warnings", weekStart],
    queryFn: () =>
      unwrap(
        api.GET("/weeks/{week_start}/warnings", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    enabled: !!me.data,
  });

  const publicationQuery = useQuery({
    queryKey: ["publication", weekStart],
    queryFn: async () => {
      const { data, response } = await api.GET("/weeks/{week_start}/publication", {
        params: { path: { week_start: weekStart } },
      });
      if (response.status === 404) return null;
      return data ?? null;
    },
    enabled: !!me.data,
  });

  const [publishConfirm, setPublishConfirm] = useState(false);
  const shortfallsQuery = useShortfalls(weekStart, !!me.data && !past);
  // The server refuses to publish while anyone is unticked; this says so before pressing.
  const waiting = shortfallsQuery.data?.people.filter((entry) => !entry.approval).length ?? 0;

  const publishMutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/weeks/{week_start}/publish", {
          params: { path: { week_start: weekStart } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["publication", weekStart] });
      setPublishConfirm(false);
    },
    onError: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
    },
  });

  const [assignTarget, setAssignTarget] = useState<{
    shift: ShiftOut;
    slot: PositionOut;
  } | null>(null);

  const [cancelTarget, setCancelTarget] = useState<ShiftOut | null>(null);
  const [hideTarget, setHideTarget] = useState<ShiftOut | null>(null);
  const [freeTarget, setFreeTarget] = useState<ShiftOut | null>(null);

  const [removeTarget, setRemoveTarget] = useState<{
    shift: ShiftOut;
    slot: PositionOut;
  } | null>(null);

  const removeMutation = useMutation({
    mutationFn: ({ shift, slot }: { shift: ShiftOut; slot: PositionOut }) =>
      unwrap(
        api.DELETE("/shifts/{shift_id}/positions/{slot_id}/person", {
          params: {
            path: { shift_id: shift.id, slot_id: slot.slot_id },
            query: { employee_id: slot.person!.employee_id },
          },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] });
      setRemoveTarget(null);
    },
  });

  // A paid room for the person on a position (לינה), or taking it back.
  const lodgingMutation = useMutation({
    mutationFn: ({
      shift,
      slot,
      lodging,
    }: {
      shift: ShiftOut;
      slot: PositionOut;
      lodging: boolean;
    }) =>
      unwrap(
        api.PUT("/shifts/{shift_id}/positions/{slot_id}/lodging", {
          params: { path: { shift_id: shift.id, slot_id: slot.slot_id } },
          body: { employee_id: slot.person!.employee_id, lodging },
        }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["shifts", weekStart] }),
  });
  const changeLodging = (shift: ShiftOut, slot: PositionOut, lodging: boolean) =>
    lodgingMutation.mutate({ shift, slot, lodging });

  const days = weekDays(weekStart);
  const shifts = shiftsQuery.data ?? [];

  if (me.data && me.data.permission_role !== "manager") {
    return <Navigate to="/" replace />;
  }

  function shiftsForDay(day: Date): ShiftOut[] {
    const dayStr = toLocalDate(day);
    return shifts
      .filter((s) => israelDay(s.report_at) === dayStr)
      .sort((a, b) => new Date(a.report_at).getTime() - new Date(b.report_at).getTime());
  }

  return (
    // The columns need the whole width.
    <Stack maw={view === "columns" ? undefined : 900} miw={0}>
      {/* The bar keeps one width in both views, so switching does not move it. */}
      <Stack maw={900} w="100%" gap="md" data-bar>
      <Group justify="space-between" wrap="nowrap">
        <Stack gap={4}>
          <Title order={2}>תכנון שבועי — {formatWeekRange(weekStart)}</Title>
          {publicationQuery.data != null && (
            <Text size="xs" c="dimmed">
              פורסם ב-{new Date(publicationQuery.data.published_at).toLocaleString("he-IL", { timeZone: "Asia/Jerusalem" })}
            </Text>
          )}
        </Stack>
        {!past && (
          <Group gap="xs" justify="flex-end">
            <Button
              leftSection={<IconSend size={16} />}
              variant={publicationQuery.data != null ? "light" : "filled"}
              onClick={() => setPublishConfirm(true)}
            >
              {publicationQuery.data != null ? "פרסם שוב" : "שלח פרסום"}
            </Button>
            <DraftsButton weekStart={weekStart} shifts={shifts} />
            <RunSchedulerButton weekStart={weekStart} shifts={shifts} />
          </Group>
        )}
      </Group>

      <Group justify="space-between">
        <WeekNav weekStart={weekStart} to={(segment) => `/weeks/${segment}/plan`} />
        <Group gap="xs">
          <WeekViewSwitch view={view} onChange={setView} />
          {publicationQuery.data != null && <PublicationVersionsButton weekStart={weekStart} />}
          <Button component={Link} viewTransition to={`/weeks/${weekSegment(weekStart)}/recap`} variant="default" size="compact-sm">
            סיכום שבועי
          </Button>
        </Group>
      </Group>
      </Stack>
      {past && (
        <Alert variant="light" color="gray">
          שבוע שהסתיים: לצפייה בלבד
        </Alert>
      )}

      <ErrorNote error={shiftsQuery.error} />
      {shiftsQuery.isLoading && <Loader size="sm" />}

      {view === "columns" && (
        <ShiftColumns
          weekStart={weekStart}
          shifts={shifts}
          onAssign={past ? undefined : (shift, slot) => setAssignTarget({ shift, slot })}
          onRemove={past ? undefined : (shift, slot) => setRemoveTarget({ shift, slot })}
          onLodging={past ? undefined : changeLodging}
          onCancel={past ? undefined : setCancelTarget}
          onHide={setHideTarget}
          onFree={past ? undefined : setFreeTarget}
        />
      )}

      {view === "list" && days.map((day) => {
        const dayShifts = shiftsForDay(day);
        return (
          <div key={day.toISOString()}>
            <Text size="sm" fw={600} c="dimmed" mt="md" mb="xs">
              {formatDayHeader(day)}
            </Text>
            {dayShifts.length === 0 ? (
              <Text size="sm" c="dimmed" ps="sm">
                אין משמרות
              </Text>
            ) : (
              <Stack gap="sm">
                {dayShifts.map((shift) => (
                  <ShiftPlanCard
                    key={shift.id}
                    readOnly={past}
                    shift={shift}
                    onAssign={(slot) => setAssignTarget({ shift, slot })}
                    onRemove={(slot) => setRemoveTarget({ shift, slot })}
                    onLodging={(slot, lodging) => changeLodging(shift, slot, lodging)}
                    onCancel={() => setCancelTarget(shift)}
                    onHide={() => setHideTarget(shift)}
                    onFree={() => setFreeTarget(shift)}
                  />
                ))}
              </Stack>
            )}
            <OfficePlanBox weekStart={weekStart} day={day} readOnly={past} />
          </div>
        );
      })}

      {view === "columns" && (
        <OfficeWeek weekStart={weekStart} days={days} readOnly={past} />
      )}

      {me.data && !past && <PrioritiesPanel weekStart={weekStart} shifts={shifts} />}

      {me.data && !past && <ShortfallPanel weekStart={weekStart} />}

      {warningsQuery.data && !past && (
        <WarningsPanel warnings={warningsQuery.data} />
      )}

      <CancelShiftModal
        shift={cancelTarget}
        weekStart={weekStart}
        onClose={() => setCancelTarget(null)}
      />
      <HideShiftModal shift={hideTarget} weekStart={weekStart} onClose={() => setHideTarget(null)} />

      <ScrambleFreeModal
        shift={freeTarget}
        weekStart={weekStart}
        onClose={() => setFreeTarget(null)}
      />

      {assignTarget && (
        <AssignModal
          shift={assignTarget.shift}
          slot={assignTarget.slot}
          weekStart={weekStart}
          onClose={() => setAssignTarget(null)}
        />
      )}

      <Modal
        opened={publishConfirm}
        onClose={() => setPublishConfirm(false)}
        title="פרסום הסידור"
      >
        <Stack>
          <Text size="sm">
            {publicationQuery.data
              ? "הסידור כבר פורסם. פרסום נוסף יעדכן את העובדים עם הגרסה הנוכחית."
              : "לאחר הפרסום, כל העובדים יוכלו לראות את הסידור לשבוע זה."}
          </Text>
          {waiting > 0 && (
            <Alert variant="light" color="orange">
              עובדים מתחת לחוזה שעוד לא אושרו: {waiting}. סמנו אותם ברשימה "מתחת לחוזה" בתחתית
              העמוד.
            </Alert>
          )}
          <ErrorNote error={publishMutation.error} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setPublishConfirm(false)}>
              ביטול
            </Button>
            <Button
              leftSection={<IconSend size={16} />}
              loading={publishMutation.isPending}
              disabled={waiting > 0}
              onClick={() => publishMutation.mutate()}
            >
              {publicationQuery.data != null ? "פרסם שוב" : "שלח פרסום"}
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={removeTarget !== null}
        onClose={() => setRemoveTarget(null)}
        title="הסרת עובד ממשמרת"
      >
        {removeTarget && (
          <Stack>
            <Text size="sm">
              האם להסיר את {removeTarget.slot.person?.first_name}{" "}
              {removeTarget.slot.person?.last_name} מ
              {roleName(removeTarget.slot.job_role, removeTarget.slot.position)}?
            </Text>
            <ErrorNote error={removeMutation.error} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setRemoveTarget(null)}>
                ביטול
              </Button>
              <Button
                color="red"
                loading={removeMutation.isPending}
                onClick={() => removeMutation.mutate(removeTarget)}
              >
                הסר
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  );
}

function ShiftPlanCard({
  shift,
  readOnly,
  onAssign,
  onRemove,
  onLodging,
  onCancel,
  onHide,
  onFree,
}: {
  shift: ShiftOut;
  readOnly: boolean;
  onAssign: (slot: PositionOut) => void;
  onRemove: (slot: PositionOut) => void;
  onLodging: (slot: PositionOut, lodging: boolean) => void;
  onCancel: () => void;
  onHide: () => void;
  onFree: () => void;
}) {
  const cancelled = shift.cancellation !== null;
  return (
    <Card
      withBorder
      p="sm"
      style={cancelled ? { borderColor: "var(--mantine-color-red-6)" } : undefined}
    >
      <Group justify="space-between" mb="sm" wrap="nowrap">
        <Group gap="xs">
          <Text fw={600} size="sm">
            <span dir="ltr">{formatTime(shift.report_at)}–{formatTime(shift.end_at)}</span>
          </Text>
          <Badge size="sm" variant="light">
            {shift.tool_name}
          </Badge>
          <SequenceBadge shift={shift} />
          <ScrambleBadge shift={shift} />
          <DraftBadge shift={shift} />
          <CancelBadge shift={shift} />
          {!cancelled && <NoVehicleBadge shift={shift} />}
        </Group>
        <Group gap="xs" wrap="nowrap">
          <Text size="sm" c="dimmed" truncate style={{ maxWidth: 200 }}>
            {shift.location}
          </Text>
          {shift.is_scramble && !cancelled && !readOnly && (
            <Button size="compact-xs" variant="light" color="orange" onClick={onFree}>
              מי פנוי
            </Button>
          )}
          {cancelled ? (
            <Button size="compact-xs" variant="light" color="red" onClick={onHide}>
              הורד מהשבועית
            </Button>
          ) : (
            !readOnly &&
            !shift.is_draft && (
              <Tooltip label="בטל משמרת">
                <ActionIcon
                  variant="subtle"
                  color="orange"
                  size="sm"
                  aria-label="בטל משמרת"
                  onClick={onCancel}
                >
                  <IconX size={16} />
                </ActionIcon>
              </Tooltip>
            )
          )}
        </Group>
      </Group>

      <Stack gap={6}>
        {shift.positions.map((pos) =>
          cancelled ? (
            <Group key={pos.slot_id} gap="xs" wrap="nowrap" ps="xs">
              <Text size="sm" c="dimmed" style={{ minWidth: 120 }}>
                {roleName(pos.job_role, pos.position)}:
              </Text>
              <CancelledName shift={shift} position={pos} />
            </Group>
          ) : (
            <PositionRow
              key={pos.slot_id}
              pos={pos}
              readOnly={readOnly}
              onAssign={() => onAssign(pos)}
              onRemove={() => onRemove(pos)}
              onLodging={(lodging) => onLodging(pos, lodging)}
            />
          ),
        )}
      </Stack>
      {!readOnly && <DraftActions shift={shift} />}
    </Card>
  );
}

function PositionRow({
  pos,
  readOnly,
  onAssign,
  onRemove,
  onLodging,
}: {
  pos: PositionOut;
  readOnly: boolean;
  onAssign: () => void;
  onRemove: () => void;
  onLodging: (lodging: boolean) => void;
}) {
  return (
    <Group justify="space-between" gap="xs" wrap="nowrap" ps="xs">
      <Text size="sm" c="dimmed" style={{ minWidth: 120 }}>
        {roleName(pos.job_role, pos.position)}:
      </Text>
      {pos.person ? (
        <Group gap={4} wrap="nowrap" style={{ flex: 1 }}>
          <Text size="sm" style={{ flex: 1 }}>
            {pos.person.first_name} {pos.person.last_name} <LodgingBadge position={pos} />
          </Text>
          {!readOnly && <LodgingToggle position={pos} onToggle={onLodging} />}
          {!readOnly && (
            <Tooltip label="הסר מהמשמרת">
              <ActionIcon
                size="xs"
                variant="subtle"
                color="red"
                aria-label="הסר מהמשמרת"
                onClick={onRemove}
              >
                <IconUserMinus size={14} />
              </ActionIcon>
            </Tooltip>
          )}
        </Group>
      ) : pos.missing && readOnly ? (
        <Badge color="red" variant="light" style={{ flex: 1 }}>
          חסר
        </Badge>
      ) : pos.missing ? (
        <Button
          size="compact-xs"
          color="red"
          variant="light"
          onClick={onAssign}
          style={{ flex: 1 }}
        >
          חסר — לחצו לשיבוץ
        </Button>
      ) : (
        <Text size="sm" c="dimmed">
          —
        </Text>
      )}
    </Group>
  );
}
