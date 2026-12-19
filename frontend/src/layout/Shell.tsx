import { AppShell, Box, Burger, Button, Group, NavLink, ScrollArea, Text, Title } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { IconChevronDown, IconLogout } from "@tabler/icons-react";
import { Fragment, useState } from "react";
import { Outlet, NavLink as RouterLink, useLocation } from "react-router";

import { isManager, useMe } from "../auth/session";
import { LogoMark } from "../brand/Logo";
import { useLogout } from "../auth/useLogout";
import { NotificationBell } from "../notifications/NotificationBell";
import { type MenuGroup, menuFor } from "./menu";
import { markTransition } from "../brand/transition";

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
          {menuFor(isManager(me), me.agents_enabled).map((group, index) =>
            group.title ? (
              <MenuSection
                key={group.title}
                group={group}
                title={group.title}
                path={location.pathname}
                onChoose={close}
              />
            ) : (
              <Fragment key={index}>
                {group.items.map((item) => (
                  <MenuLink
                    key={item.path}
                    item={item}
                    active={location.pathname === item.path}
                    onChoose={close}
                  />
                ))}
              </Fragment>
            ),
          )}
        </ScrollArea>
      </AppShell.Navbar>

      <AppShell.Main className="aero-screen">
        <Outlet />
      </AppShell.Main>
    </AppShell>
  );
}

function MenuLink({
  item,
  active,
  onChoose,
}: {
  item: MenuGroup["items"][number];
  active: boolean;
  onChoose: () => void;
}) {
  return (
    <NavLink
      component={RouterLink}
      to={item.path}
      viewTransition
      label={item.label}
      active={active}
      onClick={() => {
        markTransition("menu");
        onChoose();
      }}
    />
  );
}

/**
 * An orange title that opens and closes its group. The group holding the current screen is
 * open until the user closes it.
 */
function MenuSection({
  group,
  title,
  path,
  onChoose,
}: {
  group: MenuGroup;
  title: string;
  path: string;
  onChoose: () => void;
}) {
  const holdsCurrent = group.items.some((item) => item.path === path);
  // Empty until the user clicks the title; then their choice wins.
  const [chosen, setChosen] = useState<boolean | null>(null);
  const opened = chosen ?? holdsCurrent;
  return (
    <>
      <NavLink
        component="button"
        label={
          <Text size="md" fw={800} c="orange">
            {title}
          </Text>
        }
        rightSection={
          <IconChevronDown
            size={16}
            aria-hidden
            style={{ transform: opened ? "rotate(180deg)" : undefined, transition: "transform 150ms" }}
          />
        }
        aria-expanded={opened}
        onClick={() => setChosen(!opened)}
        mt={4}
      />
      {/* Drawn only while open, so a closed group's links are not in the page at all. */}
      {opened && (
        <Box ps="sm">
          {group.items.map((item) => (
            <MenuLink key={item.path} item={item} active={path === item.path} onChoose={onChoose} />
          ))}
        </Box>
      )}
    </>
  );
}
