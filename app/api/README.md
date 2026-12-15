# API

HTTP only: read the request, call a service, turn its exceptions into error codes, **commit**, and shape the answer. No rule lives here. Each request depends on `deps.py` to say who may call it, and `tests/test_access.py` lists every request in one access group.

Start with `deps.py`, then `rostering/swaps.py` as an example of a router. To find the files of one topic, use `docs/feature-map.md`.

| File | What it is |
|---|---|
| `people/` | Requests about accounts, signing in and employees' details. Its files are listed in `people/README.md`. |
| `planning/` | Requests about the week: availability, priorities, running the scheduler, drafts and publication. Its files are listed in `planning/README.md`. |
| `rostering/` | Requests about shifts, sites, shift types and swaps. Its files are listed in `rostering/README.md`. |
| `messaging/` | Requests about the inbox and phone notifications. Its files are listed in `messaging/README.md`. |
| `agent_actions.py` | What a person's agents asked to do: list, approve, reject (D22). The person's own only. |
| `agents.py` | The approval screen for a new agent, and the list of connected ones (D22). Every user, for their own account only. The OAuth and MCP addresses themselves are in… |
| `audit.py` | General managers read the security audit log and the record of logins. There is no request that changes either. |
| `calendar.py` | The calendar: general events from managers, and personal absences. |
| `client_address.py` | The network address a request came from, for the limits on logging in and signing up. |
| `deps.py` | Who is making a request. Every endpoint that needs a user depends on this file. |
| `errors.py` | One error format for every response (D9). |
| `inputs.py` | Input types shared by requests. |
| `protection.py` | Checks that run on requests before any endpoint sees them (D9). |
| `request_log.py` | Production logs: one JSON line per record, each tied to the request that caused it. |
| `security_headers.py` | Headers that tell the browser what this app never does (D9). Added in production. |
| `aircraft.py` | Aircraft by tail number: everyone reads, general managers add, change and retire. |
| `sorties.py` | Sortie records (תיעודי גיחה): any signed-in worker writes, changes, deletes and reads. |
| `tools.py` | Tools and their colors: the manager's sidebar screen. General managers only. |
| `vehicles.py` | Vehicles and kilometer readings: everyone reports, managers decide and keep the list. |
