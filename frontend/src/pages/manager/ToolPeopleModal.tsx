import { Checkbox, Group, Loader, Modal, Stack, Text } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorNote } from "../../layout/ErrorNote";

type Person = components["schemas"]["CertifiedPerson"];
type ToolOut = components["schemas"]["ToolOut"];

const ROLES = [
  ["operator", "is_operator", "מפעיל"],
  ["technician", "is_technician", "טכנאי"],
] as const;

/** Everyone who works here, to mark who may fly this tool. Each mark is saved at once. */
export function ToolPeopleModal({ tool, onClose }: { tool: ToolOut; onClose: () => void }) {
  const queryClient = useQueryClient();
  const key = ["tool-certifications", tool.id];
  const people = useQuery({
    queryKey: key,
    queryFn: () =>
      unwrap(
        api.GET("/tools/{tool_id}/certifications", { params: { path: { tool_id: tool.id } } }),
      ),
  });

  const mark = useMutation({
    mutationFn: ({ person, change }: { person: Person; change: Partial<Person> }) => {
      const next = { ...person, ...change };
      return unwrap(
        api.PUT("/tools/{tool_id}/certifications/{account_id}", {
          params: { path: { tool_id: tool.id, account_id: person.account_id } },
          body: { version: person.version, operator: next.operator, technician: next.technician },
        }),
      );
    },
    // Also after a refusal, which may mean the list is out of date.
    onSettled: async () => {
      queryClient.invalidateQueries({ queryKey: ["user-profile"] });
      await queryClient.invalidateQueries({ queryKey: key });
    },
  });

  return (
    <Modal opened onClose={onClose} title={`מוסמכים על ${tool.name}`} size="lg">
      <Stack gap="xs">
        {tool.retired && (
          <Text size="sm" c="dimmed">
            הכלי יצא משימוש: אפשר רק להסיר הסמכות.
          </Text>
        )}
        <ErrorNote error={people.error ?? mark.error} />
        {people.isLoading && <Loader size="sm" />}
        {people.data?.map((person) => {
          const name = `${person.first_name} ${person.last_name}`;
          return (
            <Group key={person.account_id} justify="space-between" wrap="nowrap">
              <Text size="sm">{name}</Text>
              <Group gap="md" wrap="nowrap">
                {ROLES.map(([role, holds, label]) => (
                  <Checkbox
                    key={role}
                    label={label}
                    aria-label={`${label}: ${name}`}
                    checked={person[role]}
                    // Only for a job role the person holds.
                    disabled={!person[holds] || mark.isPending || (tool.retired && !person[role])}
                    onChange={(event) =>
                      mark.mutate({ person, change: { [role]: event.currentTarget.checked } })
                    }
                  />
                ))}
              </Group>
            </Group>
          );
        })}
      </Stack>
    </Modal>
  );
}
