# Weeks

The pieces a week is built from: the roster as a list or as columns, shift forms, scheduler options, drafts, priorities, warnings and the small helpers that write shifts as Hebrew text. `../pages/manager/WeekPlanPage.tsx` puts most of them together.

Start with `RosterGrid.tsx`, then `ShiftFormModal.tsx`. Files ending in `Query.ts` hold the shared query keys, so one change refreshes every part of the week.

| File | What it is |
|---|---|
| `AbsenceList.tsx` | The approved absences of a week. |
| `AssignModal.tsx` | Two-step modal: pick a person, then confirm if there are warnings. |
| `Cancellation.tsx` | A red tag on a cancelled shift; nothing on one that is held. |
| `Candidates.tsx` | Who could fill a missing position, from the rules alone: the free first, then the rest with why. |
| `candidatesQuery.ts` | Reads that list; tells whether the add-on is off. |
| `ConstraintFormModal.tsx` | Form for adding or changing a constraint, for an employee or for a manager acting on one. |
| `ConstraintList.tsx` | The week's constraints with their add, edit and delete dialogs, for one's own week and for a manager's view of an employee. |
| `DraftCard.tsx` | One saved roster as it would be if applied now: how it compares, what it changes, and what has to be confirmed first. |
| `Drafts.tsx` | The week's saved drafts: save the roster, compare up to three, apply one, delete. |
| `EntryFormFooter.tsx` | The error, cancel and save at the end of the constraint and preference forms. |
| `LimitingEmployees.tsx` | The few people whose constraints block the most positions: where the week is tight. |
| `NeededDays.tsx` | How hard each day of the week is to staff. |
| `NotSubmitted.tsx` | Who has not sent their constraints for the week, and what that means for the roster. |
| `LodgingControls.tsx` | "(לינה)" next to a name, and a manager's switch to give a person a paid room or take it back. |
| `OfficeDuties.tsx` | Office work (עובדי משרד): requirements per day on the demand page, and the light orange box in the weekly plan with who is on each. |
| `NoVehicleBadge.tsx` | Red when a shift has no vehicle, or a place for one that was never chosen. |
| `OptionCard.tsx` | One possible roster: how it compares, and whom it would place. |
| `PreferenceBadges.tsx` | The preferred days of a week, each removable where the viewer may. |
| `PreferenceFormModal.tsx` | Form for a preferred day. |
| `Priorities.tsx` | The coordinator's weekly priorities: the list and the form. |
| `PublicationVersions.tsx` | Every time the week was published, and the roster each time showed. |
| `RosterGrid.tsx` | A week to look at: a column for each day, and in it each shift with its crew. |
| `RunResult.tsx` | What was saved after applying an option. |
| `RunScheduler.tsx` | The button and options for running the scheduler on a week. |
| `SaveDraft.tsx` | Saving the week's roster, or one generated option, as a named draft (D23). |
| `DraftShift.tsx` | A shift added after publication (טיוטה): its tag, and the manager's "הרץ שיבוץ", "הוסף לתכנון שבועי" and "הסר" with their confirmations. |
| `ScrambleBadge.tsx` | A shift that was not in the weekly plan and came up suddenly. |
| `ScrambleFree.tsx` | Who is free for a scramble shift, with a button to assign each. |
| `SequenceBadge.tsx` | Whether the shift is an air sequence or a ground one. |
| `ShiftColumns.tsx` | The column view of a week: one column per day. |
| `ShiftExtras.tsx` | A shift's sequence type, vehicles with their notes, project number and notes, as lines. |
| `ShiftFormModal.tsx` | Creating or changing a shift: site, times, tool, crew and vehicles. |
| `ShiftReadCard.tsx` | A shift in a list, for reading only. |
| `Shortfalls.tsx` | Everyone below their contract. |
| `VehicleRows.tsx` | The vehicles that go out on a shift, each with a note for this shift. |
| `WarningsPanel.tsx` | The warnings about a week's roster. None of them blocks anything. |
| `WeekNav.tsx` | Moves between weeks. |
| `WeekViewSwitch.tsx` | The switch between the list and the columns. |
| `cancelText.ts` | The server decides the label from how long before the report time it was cancelled. |
| `draftQuery.ts` | The query key and loader for a week's saved drafts. |
| `entryText.ts` | Day names and moments, in Hebrew, for constraints, preferences and absences. |
| `explanationText.ts` | An option's explanation in Hebrew. |
| `optionShifts.ts` | The shifts an option says something about, by time. |
| `priorityQuery.ts` | The query key for a week's priorities, under the week's "shifts" key so a roster change refreshes them. |
| `priorityText.ts` | How the coordinator's weekly priorities are written on the screen. |
| `publishedWeek.ts` | A week as employees see it: when it was published, and its shifts once it was. |
| `shiftText.ts` | How shifts and positions are written on the screens. |
| `shiftVehicles.ts` | True when every row names a vehicle, and there is at least one. |
| `shortfallQuery.ts` | The query key for people below their contract, under the week's "shifts" key. |
| `siteTimes.ts` | Each time after the report, with how long after the one before it the site expects it. |
| `usersQuery.ts` | Everyone approved, for choosing a person: on the assign dialog and the priorities form. |
| `weekDates.ts` | Week calculation utilities. |
| `weekView.ts` | Whether weeks are shown as a list or as columns. |
| `RosterMeasures.tsx` | How a possible roster does: the lines an option and a draft share. |
