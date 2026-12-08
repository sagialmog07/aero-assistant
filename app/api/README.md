# API

HTTP only: read the request, call a service, turn its exceptions into error codes, **commit**, and shape the answer. No rule lives here. Each request depends on `deps.py` to say who may call it, and `tests/test_access.py` lists every request in one access group.

Start with `deps.py`, then `swaps.py` as an example of a router. To find the files of one topic, use `docs/feature-map.md`.

| File | What it is |
|---|---|
| `agent_actions.py` | What a person's agents asked to do: list, approve, reject (D22). The person's own only. |
| `agents.py` | The approval screen for a new agent, and the list of connected ones (D22). Every user, for their own account only. The OAuth and MCP addresses themselves are in… |
| `audit.py` | General managers read the security audit log. There is no request that changes it. |
| `auth.py` | Sign-up, log in and out, "who am I", passwords and the two sign-in limits. |
| `availability.py` | An employee's week: constraints and preferred days (the "my constraints" screen). |
| `calendar.py` | The calendar: general events from managers, and personal absences. |
| `certifications.py` | A certification as requests and answers carry it. |
| `client_address.py` | The network address a request came from, for the limits on logging in and signing up. |
| `deps.py` | Who is making a request. Every endpoint that needs a user depends on this file. |
| `drafts.py` | Saved rosters (D23): save, list, compare, apply and delete. General managers only. |
| `employees.py` | Requests about employees' details: managers edit anyone's, everyone reads their own. |
| `errors.py` | One error format for every response (D9). |
| `inputs.py` | Input types shared by requests. |
| `notifications.py` | A person's own inbox. |
| `priorities.py` | The coordinator's weekly priorities (D18). General managers only. |
| `protection.py` | Checks that run on requests before any endpoint sees them (D9). |
| `publication.py` | Roster publication: publish a week and let employees read the published roster. |
| `push.py` | Letting a browser ask for phone notifications. |
| `request_log.py` | Production logs: one JSON line per record, each tied to the request that caused it. |
| `scheduling.py` | Running the scheduler, and the warnings about a week's roster. General managers only. |
| `security_headers.py` | Headers that tell the browser what this app never does (D9). Added in production. |
| `shift_types.py` | Shift types, such as "netz": the manager's sidebar screen. General managers only. |
| `shifts.py` | Client shifts: creating them, the week's list with its "חסר" positions, changing, cancelling and deleting them, and removing a person from a position. General… |
| `sites.py` | Sites and their default times: the manager's sidebar screen. General managers only. |
| `swaps.py` | Swap requests (D28): ask to be replaced, volunteer, and the manager's approval. |
| `tools.py` | Tools and their colors: the manager's sidebar screen. General managers only. |
| `users.py` | Requests for general managers about sign-ups and users. |
| `vehicles.py` | Vehicles and kilometer readings: everyone reports, managers decide and keep the list. |
