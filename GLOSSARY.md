# Assistant

A personal assistant that keeps a journal of things you want to act on, plans when you will do them, and reminds you at the right time.

## Language

**Owner**:
The one person the assistant works for. Every **Reminder** belongs to an owner.
_Avoid_: Account, customer

**Reminder**:
Something the **Owner** wants to be told about at a **Due time**, with a title and optional notes.
_Avoid_: Alert, notification, todo. A **Task** takes time; a reminder only happens at a moment.

**Quick reminder**:
A **Reminder** the **Owner** made directly, not one announcing a **Block**. It shows in the **Day plan** but takes no time.
_Avoid_: Timed task

**Due time**:
The moment a **Reminder** should be brought to the **Owner**, stored as an instant and shown in the reminder's time zone.
_Avoid_: Deadline, alarm time

**Fire**:
What happens when a **Reminder**'s **Due time** arrives: it is claimed once and a `reminder.due` event is emitted. Firing decides; delivering is separate.
_Avoid_: Trigger, send

**Snooze**:
Moving an open **Reminder** to a later **Due time**, which lets it **Fire** again.
_Avoid_: Postpone, reschedule

**Entry**:
Something the **Owner** wrote or saved in the journal, with text and optional images. Every **Task** comes from one entry; adding a task directly creates a one-line entry for it.
_Avoid_: Capture, note, post, item

**Task**:
Something the **Owner** wants to get done, which takes time and so needs one or more **Blocks**. It may have a deadline, an importance and a repeat rule, and may have no duration yet, but can't be planned without one. It is open until it is completed or cancelled; only an open task can be edited or planned. A completed or cancelled task is closed. A deleted task is only marked, and is no longer listed.
_Avoid_: Todo, job, action item

**Activity**:
The kind of thing a **Task** is, such as "piano practice". Tasks with the same activity share what has been learned about how long they take.
_Avoid_: Type, category

**Commitment**:
A fixed event the **Planner** must work around and never moves, added by the **Owner** or imported from another calendar.
_Avoid_: Event, meeting, appointment

**Occurrence**:
One time a **Commitment** happens. A weekly commitment has one each week.
_Avoid_: Instance, repeat

**Imported calendar**:
A calendar kept elsewhere that the **Owner** brought in, from a file or a link. Its timed events are **Commitments** that can only be changed in the original, and happen when it says. A link is read again every hour.
_Avoid_: Subscription, feed, integration

**All-day event**:
Whole days in an **Imported calendar**, such as a birthday. It is shown in the day but blocks no time, so it is not a **Commitment**.
_Avoid_: All-day commitment

**Out of date**:
A **Day plan** that no longer holds, such as when a new **Commitment** overlaps one of its **Blocks**. Nothing moves until a new plan is submitted.
_Avoid_: Stale, invalid, dirty

**Planner**:
The part of the assistant that keeps tasks and **Day plans**. It checks each submitted plan and sets the **Due times** of its blocks; it does not choose the times itself (ADR 0007) and does not **Fire** reminders.
_Avoid_: Scheduler (that is the service that fires due reminders)

**Block**:
A stretch of time in a **Day plan** given to one **Task**. Each block has one **Reminder**, due when it starts. A moved block is a new block.
_Avoid_: Slot, session

**Pinned**:
Said of a **Block** the **Owner** wants kept where it is: a submitted **Day plan** that moves or drops it is refused. Closing or deleting its **Task** still takes it out.
_Avoid_: Locked, fixed (a **Commitment** is fixed)

**Needs attention**:
Said of an open **Task** the **Day plans** don't cover: no time, too little time, no duration, too little time before its deadline, or a deadline that has passed. It is a fact about the plans, not advice.
_Avoid_: At risk, overdue

**Day plan**:
The **Blocks** chosen for one day, submitted as a whole. Closing or deleting a **Task** also takes its unstarted blocks out. Every change makes a new version, so an earlier one can be restored.
_Avoid_: Schedule, agenda

**Check-in**:
The **Owner**'s answer when a **Block** ends: done, need more time, or didn't start. It drives replanning and what is learned about an **Activity**.
_Avoid_: Prompt, review

**Context**:
A situation the **Owner** can be in, such as "piano" or "gym", in which related **Reminders** are brought back.
_Avoid_: Mode, location, tag

**Digest**:
A scheduled summary of chosen topics sent to the **Owner**.
_Avoid_: Newsletter, briefing, feed

**History**:
The permanent list of what happened to a **Reminder**: created, **Fired**, **Snoozed**, completed or cancelled, and when. Records are only ever added.
_Avoid_: Log, audit trail, activity (an **Activity** is a kind of **Task**)
