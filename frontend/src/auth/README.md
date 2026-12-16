# Auth

Logging in and who is logged in. The session itself is an httpOnly cookie the page cannot read.

| File | What it is |
|---|---|
| `AuthCard.tsx` | The narrow card the login, sign-up and password screens sit in. |
| `canAnimate.ts` | Whether the login entrance can play: WebGL and 2D drawing exist, and the person did not ask for less motion. |
| `ChangePasswordPage.tsx` | Changing the password; also where a temporary or old password leads, since nothing else works until it is replaced. |
| `ConnectAgentPage.tsx` | The approval screen an agent sends its user to (D22). Nothing is connected until a button is pressed. |
| `LoginForm.tsx` | The login form: user name, password and the button, styled for the dark screen. |
| `LoginPage.tsx` | The login screen: the sign-in request and what follows it. |
| `LoginStage.tsx` | The login screen's layout and entrance: logo on the left, form on the right; compact on narrow windows. |
| `loginMark.ts` | The first seconds of the entrance: the logo's points and lines, drawn on a canvas. |
| `loginTimeline.ts` | The entrance's timing and the logo's turn, in one pure place (from the approved preview). |
| `login.css` | The login screen's styles. |
| `RequireLogin.tsx` | Shows the screens only to a logged-in user who may use the app. |
| `SignupPage.tsx` | The sign-up screen, with the terms of use. |
| `session.ts` | Who is logged in, read from the server. |
| `terms.ts` | The terms of use agreed to at sign-up (a draft). |
| `useLogout.ts` | Ends this device's session and forgets everything the app loaded. |
