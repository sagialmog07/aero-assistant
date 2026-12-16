import {
  Badge,
  Button,
  Card,
  Group,
  Loader,
  RingProgress,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { IconPrinter } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import { Navigate, useParams } from "react-router";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { useMe } from "../../auth/session";
import { ErrorNote } from "../../layout/ErrorNote";
import { CANCEL_KIND_LABEL } from "../../weeks/cancelText";
import { WeekNav } from "../../weeks/WeekNav";
import { formatWeekRange, weekFrom } from "../../weeks/weekDates";
import "./recap.css";

type Recap = components["schemas"]["Recap"];
type Slice = components["schemas"]["Slice"];
type Ranked = components["schemas"]["Ranked"];

const ROLE: Record<string, string> = { operator: "מטיס", technician: "טכנאי" };
// For slices with no color of their own (projects).
const PALETTE = ["#4c6ef5", "#12b886", "#fab005", "#e64980", "#7950f2", "#15aabf", "#fd7e14"];

/** "3:30" for 210 minutes. */
function hoursText(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = String(minutes % 60).padStart(2, "0");
  return `${hours}:${rest}`;
}

function dayText(day: string): string {
  const [, month, date] = day.split("-");
  return `${Number(date)}.${Number(month)}`;
}

function clock(moment: string): string {
  return new Date(moment).toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Jerusalem",
  });
}

export function WeekRecapPage() {
  const me = useMe();
  const { which } = useParams();
  const weekStart = weekFrom(which, "current");
  const query = useQuery({
    queryKey: ["recap", weekStart],
    queryFn: () =>
      unwrap(api.GET("/weeks/{week_start}/recap", { params: { path: { week_start: weekStart } } })),
    enabled: me.data?.permission_role === "manager",
  });

  if (me.data && me.data.permission_role !== "manager") {
    return <Navigate to="/" replace />;
  }
  const recap = query.data;

  return (
    <Stack className="recap-page" maw={900}>
      <Group justify="space-between" wrap="nowrap">
        <Title order={2}>סיכום שבועי — {formatWeekRange(weekStart)}</Title>
        <Button
          data-no-print
          variant="light"
          leftSection={<IconPrinter size={16} />}
          onClick={() => window.print()}
        >
          הורד כ-PDF
        </Button>
      </Group>
      <div data-no-print>
        <WeekNav weekStart={weekStart} to={(segment) => `/weeks/${segment}/recap`} />
      </div>
      <ErrorNote error={query.error} />
      {query.isLoading && <Loader size="sm" />}
      {recap && <RecapBody recap={recap} />}
    </Stack>
  );
}

function RecapBody({ recap }: { recap: Recap }) {
  return (
    <Stack gap="lg">
      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        <Donut
          title="שעות טיסה לפי כלי"
          slices={recap.flight_minutes_by_platform}
          show={hoursText}
          totalLabel="סה״כ שעות"
        />
        <Donut
          title="משמרות שיצאו לפי פרויקט"
          slices={recap.shifts_by_project.map((s) => ({ ...s, key: s.key === "" ? "ללא פרויקט" : s.key }))}
          show={String}
          totalLabel="סה״כ משמרות"
        />
        <Donut
          title="משמרות שיצאו לפי כלי"
          slices={recap.shifts_by_platform}
          show={String}
          totalLabel="סה״כ משמרות"
        />
      </SimpleGrid>

      <Section title={`משמרות שיצאו: ${recap.shifts_out}`}>
        <Text fw={600} size="sm">
          משמרות שבוטלו ({recap.cancelled.length})
        </Text>
        <Rows
          empty="לא בוטלו משמרות"
          head={["משמרת", "סוג", "סיבה", "תאריך", "כלי"]}
          rows={recap.cancelled.map((c) => [
            String(c.shift_id),
            c.kind ? (CANCEL_KIND_LABEL[c.kind as keyof typeof CANCEL_KIND_LABEL] ?? c.kind) : "",
            c.note ?? "",
            dayText(c.day),
            c.tool_name,
          ])}
        />
        <Text fw={600} size="sm" mt="sm">
          משמרות שהוקפצו ({recap.scrambles.length})
        </Text>
        <Rows
          empty="לא הוקפצו משמרות"
          head={["משמרת", "פרויקט", "תאריך", "כלי"]}
          rows={recap.scrambles.map((s) => [
            String(s.shift_id),
            s.project_number ?? "",
            dayText(s.day),
            s.tool_name,
          ])}
        />
      </Section>

      <Section title="לינות">
        <Rows
          empty="אין לינות"
          head={["שם", "תאריך", "אתר"]}
          rows={recap.lodging.map((l) => [l.employee_name, dayText(l.day), l.site])}
        />
      </Section>

      <Section title="שלושת המובילים">
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <Top title="מנהלי משמרת (שעות)" rows={recap.top_shift_managers} show={hoursText} />
          <Top title="מפעילים (שעות)" rows={recap.top_operators} show={hoursText} />
          <Top title="טכנאים (שעות)" rows={recap.top_technicians} show={hoursText} />
          <Top title="שעות טיסה" rows={recap.top_flight_hours} show={hoursText} />
          <Top title="המראות" rows={recap.top_takeoffs} show={String} />
          <Top title="נחיתות" rows={recap.top_landings} show={String} />
        </SimpleGrid>
      </Section>

      <Section title="תקלות ואירועים חריגים">
        <Text size="sm" c="dimmed">
          פיצ׳ר להמשך
        </Text>
      </Section>

      <Section title="אנשי משרד">
        <Rows
          empty="אין דרישות משרד"
          head={["תאריך", "תפקיד", "שעות", "פרויקט", "משובצים"]}
          rows={recap.office.map((o) => [
            dayText(o.day),
            ROLE[o.job_role] ?? o.job_role,
            `${clock(o.start_at)}–${clock(o.end_at)}`,
            o.project_number ?? "",
            `${o.people.join(", ") || "—"} (${o.people.length}/${o.headcount})`,
          ])}
        />
      </Section>
    </Stack>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card withBorder p="md" style={{ breakInside: "avoid" }}>
      <Title order={4} mb="xs">
        {title}
      </Title>
      <Stack gap="xs">{children}</Stack>
    </Card>
  );
}

function Rows({ head, rows, empty }: { head: string[]; rows: string[][]; empty: string }) {
  if (rows.length === 0) {
    return (
      <Text size="sm" c="dimmed">
        {empty}
      </Text>
    );
  }
  return (
    <Table withRowBorders>
      <Table.Thead>
        <Table.Tr>
          {head.map((cell) => (
            <Table.Th key={cell}>{cell}</Table.Th>
          ))}
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {rows.map((row, index) => (
          <Table.Tr key={index}>
            {row.map((cell, at) => (
              <Table.Td key={at}>{cell}</Table.Td>
            ))}
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  );
}

function Top({ title, rows, show }: { title: string; rows: Ranked[]; show: (n: number) => string }) {
  return (
    <div>
      <Text fw={600} size="sm">
        {title}
      </Text>
      {rows.length === 0 ? (
        <Text size="sm" c="dimmed">
          אין נתונים
        </Text>
      ) : (
        rows.map((row, index) => (
          <Group key={row.name} gap="xs" justify="space-between" wrap="nowrap">
            <Text size="sm">
              {index + 1}. {row.name}
            </Text>
            <Text size="sm" fw={600}>
              {show(row.value)}
            </Text>
          </Group>
        ))
      )}
    </div>
  );
}

function Donut({
  title,
  slices,
  show,
  totalLabel,
}: {
  title: string;
  slices: Slice[];
  show: (n: number) => string;
  totalLabel: string;
}) {
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);
  const colored = slices.map((slice, index) => ({
    ...slice,
    color: slice.color ?? PALETTE[index % PALETTE.length]!,
    percent: total === 0 ? 0 : Math.round((slice.value / total) * 100),
  }));
  return (
    <Card withBorder p="md" style={{ breakInside: "avoid" }}>
      <Text fw={600} size="sm" ta="center" mb="xs">
        {title}
      </Text>
      <Group justify="center">
        <RingProgress
          size={130}
          thickness={18}
          sections={
            total === 0
              ? []
              : colored.map((slice) => ({
                  value: (slice.value / total) * 100,
                  color: slice.color,
                  tooltip: slice.key,
                }))
          }
          label={
            <Text ta="center" size="xs" c="dimmed">
              {total === 0 ? "אין נתונים" : ""}
            </Text>
          }
        />
      </Group>
      <Stack gap={2} mt="xs">
        {colored.map((slice) => (
          <Group key={slice.key} gap="xs" justify="space-between" wrap="nowrap">
            <Group gap={6} wrap="nowrap">
              <Badge circle size="xs" color={slice.color} />
              <Text size="sm">{slice.key}</Text>
            </Group>
            <Text size="sm">
              {show(slice.value)} ({slice.percent}%)
            </Text>
          </Group>
        ))}
      </Stack>
      <Text size="sm" fw={700} ta="center" mt="xs">
        {totalLabel}: {show(total)}
      </Text>
    </Card>
  );
}
