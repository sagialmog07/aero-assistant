import { Card, Stack, Text, Title } from "@mantine/core";
import type { ReactNode } from "react";

/** A titled card around a table, so the tables of one page look alike. */
export function TableCard({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <Card withBorder radius="md" p="md" w="100%">
      <Stack gap="xs">
        <div>
          <Title order={3} size="h4">
            {title}
          </Title>
          {description && (
            <Text size="sm" c="dimmed">
              {description}
            </Text>
          )}
        </div>
        {children}
      </Stack>
    </Card>
  );
}
