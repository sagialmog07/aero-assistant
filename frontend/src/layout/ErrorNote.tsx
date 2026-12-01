import { Alert } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";

import { messageFor } from "../api/messages";

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) {
    return null;
  }
  return (
    <Alert color="red" icon={<IconAlertTriangle />} role="alert">
      {messageFor(error)}
    </Alert>
  );
}
