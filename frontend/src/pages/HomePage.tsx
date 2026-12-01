import { Stack, Text, Title } from "@mantine/core";

import { useMe } from "../auth/session";

export function HomePage() {
  const { data: me } = useMe();
  return (
    <Stack>
      <Title order={2}>שלום {me?.first_name}</Title>
      <Text c="dimmed">בחרו מסך מהתפריט.</Text>
    </Stack>
  );
}
