# People

Who can log in and what they may do: sign-up and approval, passwords, sessions, employees' details, permission checks and certifications. `permissions.py` is asked by almost every other service.

Start with `permissions.py`, then `accounts.py`.

| File | What it is |
|---|---|
| `accounts.py` | Sign-up, approval by a general manager, passwords and blocking. |
| `auth.py` | Logging in. |
| `passwords.py` | Password rules and hashing. Passwords are never stored, logged or put in errors. |
| `sessions.py` | Login sessions: random tokens that the server checks and can cancel. |
| `employees.py` | Reading and editing an employee's details (docs/spec.md, "עובד"). |
| `permissions.py` | Who may do what: general manager, shift manager, ownership. Every service asks it. |
| `approvals.py` | A general manager's decision on a pending request. |
| `certifications.py` | Who may fly which tool, in which job role. |
