# Limits

Things that slow down abuse. Each counts attempts in the database under a lock, so two requests at once cannot both slip under the limit (`app/models/limits.py`).

| File | What it is |
|---|---|
| `address_limit.py` | Limits on logging in and signing up from one network address. |
| `login_limit.py` | Five wrong passwords in a row lock a username for fifteen minutes. |
| `signup_limit.py` | At most 50 sign-ups a day; a general manager can open 10 more at a time. |
