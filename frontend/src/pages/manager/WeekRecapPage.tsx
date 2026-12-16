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
  ThemeIcon,
  Title,
} from "@mantine/core";
import {
  IconAlertTriangle,
  IconBan,
  IconBed,
  IconBolt,
  IconBuilding,
  IconClockHour4,
  IconPrinter,
  IconTrophy,
} from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Navigate, useParams } from "react-router";

import { api, unwrap } from "../../api/client";
import { OrbiterTakeoffIcon } from "../../brand/aircraft/icons";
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
    <Stack className="recap-page" maw={1000} gap="lg">
      <div className="recap-hero">
        <div>
          <Text className="recap-eyebrow">סיכום שבועי</Text>
          <Title order={2} className="recap-hero-title">
            {formatWeekRange(weekStart)}
          </Title>
        </div>
        <Button
          data-no-print
          variant="white"
          color="dark"
          leftSection={<IconPrinter size={16} />}
          onClick={() => window.print()}
        >
          הורד כ-PDF
        </Button>
      </div>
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
  const flightMinutes = recap.flight_minutes_by_platform.reduce((sum, s) => sum + s.value, 0);
  return (
    <Stack gap="lg">
      <div className="recap-tiles">
        <Tile icon={<OrbiterTakeoffIcon size={36} />} own label="יצאו" value={String(recap.shifts_out)} />
        <Tile icon={<IconClockHour4 size={20} />} color="blue" label="שעות טיסה" value={hoursText(flightMinutes)} />
        <Tile icon={<IconBan size={20} />} color="red" label="בוטלו" value={String(recap.cancelled.length)} />
        <Tile icon={<IconBolt size={20} />} color="yellow" label="הוקפצו" value={String(recap.scrambles.length)} />
        <Tile icon={<IconBed size={20} />} color="teal" label="לינות" value={String(recap.lodging.length)} />
      </div>

      <div className="recap-donuts">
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
      </div>

      <Section icon={<OrbiterTakeoffIcon size={30} />} own title={`משמרות שיצאו: ${recap.shifts_out}`}>
        <SimpleGrid cols={{ base: 1, md: 2 }} className="recap-two">
          <Panel color="red">
            <Text fw={600} size="sm">
              משמרות שבוטלו ({recap.cancelled.length})
            </Text>
            <Rows
              empty="לא בוטלו משמרות"
              head={["משמרת", "סוג", "סיבה", "תאריך", "כלי"]}
              rows={recap.cancelled.map((c) => [
                String(c.shift_id),
                c.kind ? (
                  <Badge key="kind" color="red" variant="light" size="sm">
                    {CANCEL_KIND_LABEL[c.kind as keyof typeof CANCEL_KIND_LABEL] ?? c.kind}
                  </Badge>
                ) : (
                  ""
                ),
                c.note ?? "",
                dayText(c.day),
                c.tool_name,
              ])}
            />
          </Panel>
          <Panel color="yellow">
            <Text fw={600} size="sm">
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
          </Panel>
        </SimpleGrid>
      </Section>

      <Section icon={<IconTrophy size={18} />} color="yellow" title="שלושת המובילים">
        <div className="recap-tops">
          <Top title="מנהלי משמרת (שעות)" rows={recap.top_shift_managers} show={hoursText} />
          <Top title="מפעילים (שעות)" rows={recap.top_operators} show={hoursText} />
          <Top title="טכנאים (שעות)" rows={recap.top_technicians} show={hoursText} />
          <Top title="שעות טיסה" rows={recap.top_flight_hours} show={hoursText} />
          <Top title="המראות" rows={recap.top_takeoffs} show={String} />
          <Top title="נחיתות" rows={recap.top_landings} show={String} />
        </div>
      </Section>

      <SimpleGrid cols={{ base: 1, md: 2 }} className="recap-two">
        <Section icon={<IconBed size={18} />} color="teal" title="לינות">
          <Rows
            empty="אין לינות"
            head={["שם", "תאריך", "אתר"]}
            rows={recap.lodging.map((l) => [l.employee_name, dayText(l.day), l.site])}
          />
        </Section>
        <Section icon={<IconAlertTriangle size={18} />} color="gray" title="תקלות ואירועים חריגים">
          <div className="recap-soon">
            <Text size="sm" c="dimmed">
              פיצ׳ר להמשך
            </Text>
          </div>
        </Section>
      </SimpleGrid>

      <Section icon={<IconBuilding size={18} />} color="blue" title="עובדי משרד">
        <Rows
          empty="אין דרישות משרד"
          head={["תאריך", "תפקיד", "שעות", "פרויקט", "משובצים"]}
          rows={recap.office.map((o) => [
            dayText(o.day),
            ROLE[o.job_role] ?? o.job_role,
            <span key="hours" dir="ltr">{clock(o.start_at)}–{clock(o.end_at)}</span>,
            o.project_number ?? "",
            `${o.people.join(", ") || "—"} (${o.people.length}/${o.headcount})`,
          ])}
        />
      </Section>
    </Stack>
  );
}

function Tile({
  icon,
  color,
  own = false,
  label,
  value,
}: {
  icon: ReactNode;
  color?: string;
  /** The icon brings its own tile, so it needs no colored circle around it. */
  own?: boolean;
  label: string;
  value: string;
}) {
  return (
    <Card withBorder p="md" className="recap-tile">
      {own ? (
        icon
      ) : (
        <ThemeIcon variant="light" color={color} size={36} radius="md" aria-hidden>
          {icon}
        </ThemeIcon>
      )}
      <div>
        <Text className="recap-tile-value">{value}</Text>
        <Text size="xs" c="dimmed">
          {label}
        </Text>
      </div>
    </Card>
  );
}

function Section({
  icon,
  color,
  own = false,
  title,
  children,
}: {
  icon: ReactNode;
  color?: string;
  own?: boolean;
  title: string;
  children: ReactNode;
}) {
  return (
    <Card withBorder p="md" radius="md" className="recap-section">
      <Group gap="xs" mb="sm" wrap="nowrap">
        {own ? (
          icon
        ) : (
          <ThemeIcon variant="light" color={color} size={30} radius="xl" aria-hidden>
            {icon}
          </ThemeIcon>
        )}
        <Title order={4}>{title}</Title>
      </Group>
      <Stack gap="xs">{children}</Stack>
    </Card>
  );
}

/** A tinted box inside a section, with a colored edge. */
function Panel({ color, children }: { color: string; children: ReactNode }) {
  return (
    <div className="recap-panel" style={{ borderInlineStartColor: `var(--mantine-color-${color}-6)` }}>
      <Stack gap="xs">{children}</Stack>
    </div>
  );
}

function Rows({ head, rows, empty }: { head: string[]; rows: ReactNode[][]; empty: string }) {
  if (rows.length === 0) {
    return (
      <Text size="sm" c="dimmed">
        {empty}
      </Text>
    );
  }
  return (
    <Table withRowBorders striped highlightOnHover className="recap-table">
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

// Gold, silver and bronze. The rank number is always written, so color is never the only sign.
const MEDAL = ["#e9b21a", "#9aa4b2", "#c2763a"];

function Top({ title, rows, show }: { title: string; rows: Ranked[]; show: (n: number) => string }) {
  const best = Math.max(1, ...rows.map((row) => row.value));
  return (
    <Card withBorder p="sm" radius="md" className="recap-top">
      <Text fw={600} size="sm" mb={6}>
        {title}
      </Text>
      {rows.length === 0 ? (
        <Text size="sm" c="dimmed">
          אין נתונים
        </Text>
      ) : (
        <Stack gap={8}>
          {rows.map((row, index) => (
            <div key={row.name}>
              <Group gap="xs" justify="space-between" wrap="nowrap">
                <Group gap={8} wrap="nowrap">
                  <span className="recap-medal" style={{ background: MEDAL[index] }} aria-hidden>
                    {index + 1}
                  </span>
                  <Text size="sm">{row.name}</Text>
                </Group>
                <Text size="sm" fw={700}>
                  {show(row.value)}
                </Text>
              </Group>
              <div className="recap-bar" aria-hidden>
                <div style={{ width: `${(row.value / best) * 100}%`, background: MEDAL[index] }} />
              </div>
            </div>
          ))}
        </Stack>
      )}
    </Card>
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
    <Card withBorder p="md" radius="md" className="recap-donut">
      <Text fw={600} size="sm" ta="center" mb="sm">
        {title}
      </Text>
      <Group justify="center">
        <RingProgress
          size={150}
          thickness={20}
          roundCaps={colored.length === 1}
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
            <Text ta="center" fw={700} size={total === 0 ? "xs" : "lg"} c={total === 0 ? "dimmed" : undefined}>
              {total === 0 ? "אין נתונים" : show(total)}
            </Text>
          }
        />
      </Group>
      <Stack gap={4} mt="sm">
        {colored.map((slice) => (
          <Group key={slice.key} gap="xs" justify="space-between" wrap="nowrap">
            <Group gap={8} wrap="nowrap">
              <span className="recap-dot" style={{ background: slice.color }} aria-hidden />
              <Text size="sm">{slice.key}</Text>
            </Group>
            <Text size="sm" dir="ltr">
              {show(slice.value)} ({slice.percent}%)
            </Text>
          </Group>
        ))}
      </Stack>
      <Text size="sm" fw={700} ta="center" mt="sm" className="recap-total">
        {totalLabel}: {show(total)}
      </Text>
    </Card>
  );
}
