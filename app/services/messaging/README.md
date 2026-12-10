# Messaging

The in-app inbox, phone notifications, and the timed jobs that send reminders. See `../README.md` for the rules every service follows.

| File | What it is |
|---|---|
| `deadline_notices.py` | What happens around a week's deadline for sending constraints (spec: weekly flow). |
| `notifications.py` | The in-app inbox. A message is a kind and values; the screens write the Hebrew sentence. |
| `push.py` | Phone notifications (web push). Off until both VAPID keys are set. |
| `reminders.py` | The handlers of timed jobs. The worker imports this module, which registers them. |
| `roster_notices.py` | Telling people about changes to their shifts. |
