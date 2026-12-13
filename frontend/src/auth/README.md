# Auth

Logging in and who is logged in. The session itself is an httpOnly cookie the page cannot read.

| File | What it is |
|---|---|
| `AuthCard.tsx` | The narrow card the login, sign-up and password screens sit in. |
| `ChangePasswordPage.tsx` | Changing the password; also where a temporary or old password leads, since nothing else works until it is replaced. |
| `ConnectAgentPage.tsx` | The approval screen an agent sends its user to (D22). Nothing is connected until a button is pressed. |
| `LoginPage.tsx` | The login screen. |
| `RequireLogin.tsx` | Shows the screens only to a logged-in user who may use the app. |
| `SignupPage.tsx` | The sign-up screen, with the terms of use. |
| `session.ts` | Who is logged in, read from the server. |
| `terms.ts` | The terms of use agreed to at sign-up (a draft). |
| `useLogout.ts` | Ends this device's session and forgets everything the app loaded. |
