# Agents

A user may connect their own agent (a program outside the app) to act for them, over MCP with OAuth 2.1 (D22). This folder only speaks the protocol; every rule stays in `app/services/agent_access.py` and the other services, so an agent has exactly its person's permissions and no more. `serve.py` mounts it at the root of the site; the data and the rules for connections and for actions that wait for approval are in `app/services`.

| File | What it is |
|---|---|
| `provider.py` | The OAuth 2.1 authorization server, as the `mcp` library asks for it: clients register, the person approves in the app, short-lived tokens follow. |
| `server.py` | The MCP server and its OAuth endpoints as one ASGI app that answers at the root of the site. |
| `tools.py` | What a connected agent can read. Every tool goes through `as_person`, which checks the connection and its owner and then calls a service. Each tool's docstring says what it does and who may call it. |
| `write_tools.py` | What a connected agent can change: week entries: its person's own, and for a general manager anyone's. Every change is recorded in the audit log. |
| `planning_tools.py` | A general manager's planning: run the scheduler, assign, deadline, priorities, drafts. |
| `shift_tools.py` | A general manager's shifts: add, change, vehicles, two-tool missions. |
| `lookup_tools.py` | Reading what other tools need to name: shift details, shift types, sites, tools, vehicles. |
| `record_tools.py` | A general manager's sites, tools, vehicles, shift types and calendar events. |
| `request_tools.py` | Absences, kilometer readings, swaps and the user's own messages. |
| `people_tools.py` | Sign-ups and users: reading, and requests to approve, edit, block and deactivate. |
| `action_tools.py` | What a connected agent can ask for that waits for its person's approval in the app, and what became of it. |

Adding a tool: write it in one of the tool files, through `as_person`, add a test in `tests/test_agents.py` for what it refuses (CLAUDE.md rule 16), and never let a dangerous action run without the person's approval in the app (`app/services/agent_actions.py`).
