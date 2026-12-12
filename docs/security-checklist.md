# What a stranger tries first

A common checklist of what someone tries on a new web app ("What a hacker tries on your vibe-coded app"), and how Aero-Assistant answers each point. Every row names the test that proves it; most of the new ones are in [`tests/test_hacker_checklist.py`](../tests/test_hacker_checklist.py), named by point number. Some points are about shops (prices, payments, coupons); for those, the row tests what plays the same part here.

| # | The attempt | Why it fails here | Proven by |
|---|---|---|---|
| 1 | Type `/admin` | There is no hidden admin area. Pages are only the app's shell; every request that returns or changes data checks the caller's role on the server. The API description (`/api/docs`) is off in production. | `test_1_there_is_no_hidden_admin_area`; `tests/test_access.py` (every request sorted by who may call it, and every manager request refused to a worker) |
| 2 | Change the ID in the address | Each service checks ownership, so another person's record answers "not found", and nothing about it is revealed. | `tests/test_access.py::test_a_worker_cannot_reach_another_workers_records`, which covers every request that takes a record of one person |
| 3 | Find an API key in the browser | The browser gets no secret. The only key it sees is the public half of the push key. Secrets live in the server's environment (D11). | `test_3_no_secret_reaches_the_browser` (sources and the built bundle), `test_3_the_browser_reads_no_setting_but_public_ones` |
| 4 | Edit the price | No prices. Here the equivalent is a worker sending a contract, role or approval with their own request. A request refuses fields it does not know (`invalid_input`), and what only a manager decides is never read from a worker's request. | `test_4_a_worker_cannot_set_what_only_a_manager_decides` |
| 5 | Order −1 items | Every amount has a lowest and a highest value. An ID or version out of range answers "not found" or "invalid input", and never crashes the server. | `test_5_every_amount_a_request_accepts_has_a_lowest_and_a_highest_value`, `test_5_no_number_in_an_address_crashes_a_request` (−1, 0 and 2⁶³ in every address); `tests/test_access.py` for text and list lengths |
| 6 | Fake a payment | No payments. Here the equivalent is approving yourself: kilometres, absences and sign-ups are approved only by a general manager, and the database refuses a decision without who and when. | `tests/test_users_api.py` (`MANAGER_REQUESTS`: every approving request refused to a worker), `test_4_…` (an absence a worker asks for stays pending) |
| 7 | Redeem it 100 times | Each decision happens once: a decided request cannot be decided again, an agent's code works once, a stale edit answers 409, and places and attempts are counted under a lock. | `tests/test_users_api.py::test_a_request_is_decided_once`, `tests/test_vehicle_service.py::test_a_decided_update_cannot_be_decided_again`, `tests/test_agents.py::test_a_code_works_once_and_a_second_try_ends_the_connection`, `tests/test_shifts_api.py::test_cancelling_twice_keeps_the_first_time`, `tests/test_limits.py::test_two_sign_ups_cannot_both_take_the_last_place`, `tests/test_drafts.py::test_only_what_was_shown_is_applied`, `tests/test_stale_writes.py` |
| 8 | Sign up as an admin | Sign-up creates a pending account with no permissions; a general manager approves it and chooses the role. Extra fields are ignored. | `test_8_signing_up_as_a_manager_gives_an_ordinary_pending_account` |
| 9 | Guess the login code | Five wrong passwords lock a username for 15 minutes, and one address cannot try many usernames. An agent's code needs PKCE and lasts 60 seconds. Sessions and tokens are long random values, stored only as hashes. | `tests/test_limits.py` (the lock tests, including attempts sent together), `tests/test_production.py::test_one_address_cannot_try_many_usernames`, `tests/test_agents.py::test_a_code_and_a_request_expire`, `tests/test_agents.py::test_only_hashes_are_stored` |
| 10 | Prompt-inject your AI | The app has no AI (D10). A person's own agent gets exactly that person's permissions, through the same services; publishing, deleting and permission changes wait for the person's approval in the app (D22). | `tests/test_agents.py::test_a_connected_agent_reads_its_persons_shifts`, `test_a_person_sees_and_disconnects_only_their_own_agents` |
| 11 | Put a script in your username | Names are stored and sent back as plain text, the screens never insert markup, and the Content Security Policy lets the page run only its own scripts. | `test_11_markup_in_a_name_is_stored_and_returned_as_text`, `test_11_the_screens_never_insert_markup`, `test_11_the_page_may_run_only_its_own_scripts`; `frontend/src/pages/manager/admin.test.tsx` ("shows markup in a name as text, never runs it") |
| 12 | Upload a non-photo | Nothing accepts a file. A request that starts to will fail this test, so whoever adds one must add type, size and storage checks. | `test_12_no_request_accepts_a_file` |
| 13 | Find `.env` in Git | `.env` is git-ignored, GitHub's push protection refuses secrets, and CI scans every commit of every branch with gitleaks. | `test_13_no_settings_file_was_ever_committed`; the `secrets` job in `.github/workflows/ci.yml` |
| 14 | Query your database | Values always go in as parameters, never joined into SQL. The database is reached only with a password, and the app logs in as a role that can read and write rows but not change or drop tables. | `test_14_no_sql_is_built_by_joining_text`, `test_14_quotes_in_text_are_just_text`; `tests/test_release.py::test_the_app_role_cannot_change_the_schema` |

## Checked on staging

These need no login, so they can be run against the live address at any time:

```
SITE=https://<staging address>
curl -s -o /dev/null -w "%{http_code}\n" $SITE/api/docs          # 404
curl -s -o /dev/null -w "%{http_code}\n" $SITE/api/admin         # 404
curl -s -o /dev/null -w "%{http_code}\n" $SITE/api/users         # 401: needs a login
curl -sI $SITE | grep -i -E "content-security-policy|strict-transport"
curl -s -X POST $SITE/api/auth/login -H "Origin: https://evil.example" \
  -H "Content-Type: application/json" -d '{}' -o /dev/null -w "%{http_code}\n"   # 403
```

## When adding a feature

A new request is sorted by who may call it (`tests/test_access.py`), so points 1, 2 and 6 cannot be skipped. A new text or number needs its limits (points 4 and 5), and a file upload or raw SQL makes this file fail until it is handled (points 12 and 14).
