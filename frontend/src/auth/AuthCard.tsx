import { Center, Flex, Paper, Stack, Title } from "@mantine/core";
import type { ReactNode } from "react";

/** The narrow card the login, sign-up and password screens sit in. */
export function AuthCard({
  title,
  icon,
  hero,
  children,
}: {
  title: string;
  icon?: ReactNode;
  /** Beside the card on a wide screen, above it on a phone. */
  hero?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Center mih="100vh" p="md" bg="#FFF4EB">
      <Flex
        direction={{ base: "column-reverse", md: "row" }}
        align="center"
        justify="center"
        gap={{ base: "md", md: 64 }}
        w="100%"
      >
        <Paper withBorder p="xl" w="100%" maw={440}>
          <Stack align="center" gap={4} mb="sm">
            {icon && (
              <Center
                aria-hidden
                w={48}
                h={48}
                bg="var(--mantine-color-orange-6)"
                c="white"
                style={{ borderRadius: "var(--mantine-radius-md)" }}
              >
                {icon}
              </Center>
            )}
            <Title order={2} ta="center">
              {title}
            </Title>
          </Stack>
          <Stack>{children}</Stack>
        </Paper>
        {hero}
      </Flex>
    </Center>
  );
}
