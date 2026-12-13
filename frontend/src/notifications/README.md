# Notifications

The bell, the inbox's text, and phone push.

| File | What it is |
|---|---|
| `NotificationBell.tsx` | The header's bell with the number of unread messages. |
| `PushSwitch.tsx` | "Allow notifications on this phone". Shown only where the server and browser can. |
| `describe.ts` | The Hebrew sentence for each kind of message the server sends; `tests/test_error_messages.py` checks it. |
| `keys.ts` | The query keys of the inbox and the unread count. |
| `push.ts` | Subscribing this browser to phone notifications. |
