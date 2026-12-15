import { Stack, Tabs, Title } from "@mantine/core";
import { Navigate, useSearchParams } from "react-router";

import { isManager, useMe } from "../../auth/session";
import { SitesPage } from "./SitesPage";
import { ToolsPage } from "./ToolsPage";

type Tab = "tools" | "sites";

/** Tools and sites, the two lists a manager sets up once, on one page (spec §3). */
export function ToolsAndSitesPage() {
  const { data: me } = useMe();
  const [params, setParams] = useSearchParams();
  const tab: Tab = params.get("tab") === "sites" ? "sites" : "tools";

  if (me && !isManager(me)) return <Navigate to="/" replace />;

  return (
    <Stack maw={800}>
      <Title order={2}>הגדרת כלים ואתרים</Title>
      {/* Only the open tab is drawn, so each list asks the server only when it is shown. */}
      <Tabs
        value={tab}
        onChange={(value) => setParams({ tab: value ?? "tools" }, { replace: true })}
        keepMounted={false}
      >
        <Tabs.List>
          <Tabs.Tab value="tools">כלים</Tabs.Tab>
          <Tabs.Tab value="sites">אתרים</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="tools" pt="md">
          <ToolsPage />
        </Tabs.Panel>
        <Tabs.Panel value="sites" pt="md">
          <SitesPage />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
