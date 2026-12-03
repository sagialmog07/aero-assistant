import { Indicator, Loader, Stack, Text } from "@mantine/core";
import { Calendar } from "@mantine/dates";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";

import { api, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { ErrorNote } from "../layout/ErrorNote";
import { israelDay, toLocalDate } from "../weeks/weekDates";
import { touches } from "./touches";

export type CalendarEntry =
  | components["schemas"]["EventOut"]
  | components["schemas"]["app__api__calendar__AbsenceOut"];

function monthBounds(day: string): [string, string] {
  const [year, month] = day.split("-").map(Number) as [number, number];
  return [toLocalDate(new Date(year, month - 1, 1)), toLocalDate(new Date(year, month, 0))];
}

/** A month at a time, past or coming. Days with something are marked; choosing one lists it. */
export function MonthView({ renderEntry }: { renderEntry: (entry: CalendarEntry) => ReactNode }) {
  const [shown, setShown] = useState(() => israelDay(new Date()));
  const [chosen, setChosen] = useState(() => israelDay(new Date()));
  const [from, to] = monthBounds(shown);
  const month = useQuery({
    queryKey: ["calendar", from],
    queryFn: () =>
      unwrap(api.GET("/calendar", { params: { query: { from_day: from, to_day: to } } })),
  });
  const entries: CalendarEntry[] = [
    ...(month.data?.events ?? []),
    ...(month.data?.absences ?? []),
  ].sort((a, b) => a.start_at.localeCompare(b.start_at));
  const onChosen = entries.filter((entry) => touches(entry, chosen));

  return (
    <Stack gap="sm">
      <Calendar
        date={shown}
        onDateChange={setShown}
        maxLevel="month"
        ariaLabels={{ previousMonth: "לחודש הקודם", nextMonth: "לחודש הבא" }}
        weekendDays={[5, 6]}
        getDayProps={(day) => ({
          selected: day === chosen,
          onClick: () => setChosen(day),
        })}
        renderDay={(day) => (
          <Indicator disabled={!entries.some((entry) => touches(entry, day))} size={7} offset={-3} color="blue">
            <div>{Number(day.slice(8, 10))}</div>
          </Indicator>
        )}
      />
      <ErrorNote error={month.error} />
      {month.isLoading && <Loader size="sm" />}
      {month.isSuccess && onChosen.length === 0 && (
        <Text size="sm" c="dimmed">
          אין אירועים או היעדרויות ביום שנבחר
        </Text>
      )}
      {onChosen.map((entry) => (
        <div key={`${entry.kind}-${entry.id}`}>{renderEntry(entry)}</div>
      ))}
    </Stack>
  );
}
