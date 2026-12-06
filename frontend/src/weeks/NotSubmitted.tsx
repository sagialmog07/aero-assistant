import { Alert } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";

type Person = { first_name: string; last_name: string };

/** Who has not sent their constraints for the week, and what that means for the roster. */
export function NotSubmitted({ people }: { people: Person[] }) {
  if (people.length === 0) return null;
  const names = people.map((p) => `${p.first_name} ${p.last_name}`).join(", ");
  return (
    <Alert color="yellow" title="לא הגישו אילוצים לשבוע הזה" icon={<IconAlertTriangle size={16} />}>
      {names}. הם שובצו כאילו הם פנויים כל השבוע. כדאי לוודא איתם שהשיבוץ מתאים.
    </Alert>
  );
}
