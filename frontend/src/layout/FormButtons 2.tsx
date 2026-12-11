import { Button, Group } from "@mantine/core";

interface Props {
  onCancel: () => void;
  saving: boolean;
  submitLabel: string;
}

/** The end of a form in a dialog: cancel, then the button that submits. */
export function FormButtons({ onCancel, saving, submitLabel }: Props) {
  return (
    <Group justify="flex-end">
      <Button variant="default" onClick={onCancel}>
        ביטול
      </Button>
      <Button type="submit" loading={saving}>
        {submitLabel}
      </Button>
    </Group>
  );
}
