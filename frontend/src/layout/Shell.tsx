import { AppShell, Burger, Button, Divider, Group, NavLink, ScrollArea, Text, Title } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { IconLogout } from "@tabler/icons-react";
import { Fragment } from "react";
import { Outlet, NavLink as RouterLink, useLocation } from "react-router";

import { isManager, useMe } from "../auth/session";
import { LogoMark } from "../brand/Logo";
import { useLogout } from "../auth/useLogout";
import { NotificationBell } from "../notifications/NotificationBell";
import { menuFor } from "./menu";

/** The frame around every screen after logging in: a header and the side menu. */
export function Shell() {
  const { data: me } = useMe();
  const [opened, { toggle, close }] = useDisclosure();
  const logout = useLogout();
  const location = useLocation();
  if (!me) {
    return null; // RequireLogin shows this only once `me` has loaded
  }

  return (
    <AppShell
      header={{ height: 56 }}
      navbar={{ width: 240, breakpoint: "sm", collapsed: { mobile: !opened } }}
      padding="md"
    >
      <AppShell.Header className="aero-header">
        <Group h="100%" px="md" justify="space-between">
          <Group>
            <Burger
              opened={opened}
              onClick={toggle}
              hiddenFrom="sm"
              size="sm"
              aria-label="תפריט"
            />
            <Group gap={8} wrap="nowrap">
              <LogoMark size={30} />
              <Title order={4}>Aero-Assistant</Title>
            </Group>
          </Group>
          <Group gap="xs">
            <NotificationBell />
            <Text size="sm" visibleFrom="xs">
              {me.first_name} {me.last_name}
            </Text>
            <Button
              variant="subtle"
              size="compact-sm"
              leftSection={<IconLogout size={16} />}
              loading={logout.isPending}
              onClick={() => logout.mutate()}
            >
              התנתקות
            </Button>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="xs" aria-label="תפריט ראשי" className="aero-menu">
        <ScrollArea>
          {menuFor(isManager(me), me.agents_enabled).map((group, index) => (
            <Fragment key={index}>
              {group.title && (
                <>
                  <Divider mt="sm" />
                  <Text size="md" fw={800} c="orange" mt="xs" mb={2} px="sm">
                    {group.title}
                  </Text>
                </>
              )}
              {group.items.map((item) => (
                <NavLink
                  key={item.path}
                  component={RouterLink}
                  to={item.path}
                  viewTransition
                  label={item.label}
                  active={location.pathname === item.path}
                  onClick={close}
                />
              ))}
            </Fragment>
          ))}
        </ScrollArea>
      </AppShell.Navbar>

      <AppShell.Main className="aero-screen">
        <Outlet />
      </AppShell.Main>
    </AppShell>
  );
}
