import "@mantine/core/styles.css";
import "@mantine/dates/styles.css";
import "./brand/brand.css";
import "./brand/transition.css";

import { DirectionProvider, MantineProvider } from "@mantine/core";
import { DatesProvider } from "@mantine/dates";
import { type QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "dayjs/locale/he";
import type { ReactNode } from "react";

import { theme } from "./theme";

/** Right to left, the theme and the server-data cache. Also used by the tests. */
export function Providers({
  children,
  queryClient,
}: {
  children: ReactNode;
  queryClient: QueryClient;
}) {
  return (
    <DirectionProvider initialDirection="rtl" detectDirection={false}>
      <MantineProvider theme={theme}>
        <DatesProvider settings={{ locale: "he", firstDayOfWeek: 0 }}>
          <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
        </DatesProvider>
      </MantineProvider>
    </DirectionProvider>
  );
}
