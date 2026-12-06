import { Accordion, Badge, Group, Stack, Text } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";

import type { components } from "../api/schema";

type WarningsOut = components["schemas"]["WarningsOut"];

const LICENSE: Record<string, string> = { regular: "רגיל", c1: "C1" };
const ROLE: Record<string, string> = { operator: "מפעיל", technician: "טכנאי" };

function name(p: { first_name: string; last_name: string }) {
  return `${p.first_name} ${p.last_name}`;
}

export function WarningsPanel({ warnings }: { warnings: WarningsOut }) {
  const total =
    warnings.missing_drivers.length +
    warnings.single_drivers.length +
    warnings.no_leads.length +
    warnings.short_breaks.length +
    warnings.vehicles_twice.length +
    warnings.not_sent.length;

  if (total === 0) return null;

  return (
    <Accordion variant="contained" mt="lg">
      <Accordion.Item value="warnings">
        <Accordion.Control
          icon={<IconAlertTriangle size={18} color="orange" />}
        >
          <Group gap="xs">
            <Text fw={500}>אזהרות</Text>
            <Badge color="orange" size="sm">
              {total}
            </Badge>
          </Group>
        </Accordion.Control>
        <Accordion.Panel>
          <Stack gap="md">
            {warnings.missing_drivers.length > 0 && (
              <WarningSection title="נהגים חסרים" color="red">
                {warnings.missing_drivers.map((w) => (
                  <Text key={w.shift_id} size="sm">
                    משמרת {w.shift_id}: חסרים{" "}
                    {[
                      w.c1 > 0 ? `${w.c1} נהגי C1` : null,
                      w.regular > 0 ? `${w.regular} נהגים רגילים` : null,
                    ]
                      .filter(Boolean)
                      .join(", ")}
                  </Text>
                ))}
              </WarningSection>
            )}

            {warnings.no_leads.length > 0 && (
              <WarningSection title="ללא מוביל / מנהל משמרת" color="orange">
                {warnings.no_leads.map((w) => (
                  <Text key={`${w.shift_id}-${w.slot_id}`} size="sm">
                    משמרת {w.shift_id} — {ROLE[w.job_role] ?? w.job_role} עמדה 1
                    {w.options.length > 0 && (
                      <>: אפשרויות: {w.options.map(name).join(", ")}</>
                    )}
                  </Text>
                ))}
              </WarningSection>
            )}

            {warnings.single_drivers.length > 0 && (
              <WarningSection title="נהג יחיד לרכב" color="yellow">
                {warnings.single_drivers.map((w, i) => (
                  <Text key={i} size="sm">
                    משמרת {w.shift_id} — רישיון {LICENSE[w.license] ?? w.license}:{" "}
                    {name(w.person)} (נהג יחיד)
                  </Text>
                ))}
              </WarningSection>
            )}

            {warnings.short_breaks.length > 0 && (
              <WarningSection title="מנוחה קצרה בין משמרות" color="yellow">
                {warnings.short_breaks.map((w, i) => (
                  <Text key={i} size="sm">
                    {name(w.person)}: {w.minutes} דקות בין משמרות {w.first_shift_id} ו-
                    {w.second_shift_id}{" "}
                    <Badge
                      color={w.level === "red" ? "red" : "yellow"}
                      size="xs"
                    >
                      {w.level === "red" ? "קריטי" : "אזהרה"}
                    </Badge>
                  </Text>
                ))}
              </WarningSection>
            )}

            {warnings.vehicles_twice.length > 0 && (
              <WarningSection title="רכב במשמרות חופפות" color="orange">
                {warnings.vehicles_twice.map((w) => (
                  <Text key={w.vehicle_id} size="sm">
                    {w.vehicle_name}: משמרות {w.shift_ids.join(", ")}
                  </Text>
                ))}
              </WarningSection>
            )}

            {warnings.not_sent.length > 0 && (
              <WarningSection title="לא הגישו אילוצים לשבוע" color="gray">
                {warnings.not_sent.map((w, i) => (
                  <Text key={i} size="sm">
                    {name(w.person)} (משמרת {w.shift_id})
                  </Text>
                ))}
              </WarningSection>
            )}
          </Stack>
        </Accordion.Panel>
      </Accordion.Item>
    </Accordion>
  );
}

function WarningSection({
  title,
  color,
  children,
}: {
  title: string;
  color: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <Text size="sm" fw={600} c={color} mb={4}>
        {title}
      </Text>
      <Stack gap={2}>{children}</Stack>
    </div>
  );
}
