# API: people

HTTP for accounts, signing in and employees' details. The rules are in `app/services/`.

| File | What it is |
|---|---|
| `auth.py` | Sign-up, log in and out, "who am I", passwords and the two sign-in limits. |
| `users.py` | Requests for general managers about sign-ups and users. |
| `employees.py` | Requests about employees' details: managers edit anyone's, everyone reads their own. |
| `certifications.py` | A certification as requests and answers carry it. |
