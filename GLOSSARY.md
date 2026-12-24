# Assistant

A personal assistant that keeps a journal of things you want to act on, plans when you will do them, and reminds you at the right time.

## Language

**Owner**:
The person whose data something is. Each owner has an **Account**, and sees only what is their own.
_Avoid_: User, customer

**Account**:
What an **Owner** has with the assistant: an email address, a name and all their data. It is separate from how they sign in, so a way in can be added or changed without touching the data.
_Avoid_: Profile, login

**Let in**:
To make an **Account** for an email address, so that the person who has it can sign in. Nobody can do it for themselves.
_Avoid_: Invite, register, sign up

**Sign-in**:
One browser in which an **Owner** is signed in. It ends when they sign out, end it from another one, don't use it for 30 days, or 90 days after it began.
_Avoid_: Session, login, device

**Reminder**:
Something the **Owner** wants to be told about at a **Due time**, with a title and optional notes.
_Avoid_: Alert, notification, todo. A **Task** takes time; a reminder only happens at a moment.

**Quick reminder**:
A **Reminder** the **Owner** made directly or from an **Action**, not one announcing a **Block**. It can link to an **Entry**. It shows in the **Day plan** but takes no time.
_Avoid_: Timed task

**Due time**:
The moment a **Reminder** should be brought to the **Owner**, stored as an instant and shown in the **Time zone**. A reminder has no time zone of its own.
_Avoid_: Deadline, alarm time

**Fire**:
What happens when a **Reminder**'s **Due time** arrives: it is claimed once and a `reminder.due` event is emitted. Firing decides; delivering is separate.
_Avoid_: Trigger, send

**Snooze**:
Moving an open **Reminder** to a later **Due time**, which lets it **Fire** again.
_Avoid_: Postpone, reschedule

**Entry**:
Something the **Owner** wrote or saved in the journal, with text and optional **Images**. Every **Task** comes from one entry. Its text can be edited; the version of the text goes up, but the old text isn't kept. A deleted entry is only marked, and is no longer listed; its tasks stay.
_Avoid_: Capture, note, post, item

**Image**:
A photo or picture added to an **Entry**, which has it until it is removed. A removed image is gone for good.
_Avoid_: Attachment, media, file (its content is kept in a file)

**Quick entry**:
The one-line **Entry** made for a **Task** or **Repeating task** the **Owner** added directly. The journal leaves it out unless asked. Editing it, or adding an **Image**, makes it an ordinary entry.
_Avoid_: Auto entry, stub, placeholder

**Category**:
A name on the **Owner**'s own list that **Entries** are filed under. An entry can be in several, or none. Two can't have the same name, whatever the capitals. Deleting one keeps its entries.
_Avoid_: Tag, label, folder, topic. An **Activity** is for a **Task**, and a **Context** is for a **Reminder**

**Add-on**:
A part of the journal that gives **Entries** extra fields and a way to sort by them. It never changes an entry or another add-on's fields. The **Owner** can turn one off, which hides what it holds and keeps it. Each is on until then.
_Avoid_: Plugin, extension, module

**Priority**:
How much an **Entry** matters: low, normal or high, or none until the **Owner** sets it. It is the first **Add-on**. A **Task** or **Repeating task** made from the entry starts with it as its importance, unless given its own; changing it later leaves them alone.
_Avoid_: Importance (that is a **Task**'s), urgency

**Action**:
Something in an **Entry** that may need doing, kept with the sentence it comes from. It is for a **Task** or a **Quick reminder**, and waits until the **Owner** confirms it, with or without changes, or dismisses it. A **Reading** can add one without asking, unless the owner has set that every action asks first. Only a confirmed or added one has a task or reminder. Undoing takes that back and counts as dismissing it; otherwise an answer is final.
_Avoid_: Action item, to-do

**Reading**:
Everything found in one version of an **Entry**'s text, submitted as a whole: its **Categories**, new ones to suggest, and its **Actions**. A newer one replaces only what a reading suggested and the **Owner** hasn't answered, and leaves categories the owner set alone.
_Avoid_: Analysis, extraction, parse, scan

**Suggested category**:
A name a **Reading** proposes for the **Owner**'s list of **Categories**. It is only added if the owner accepts it, which also files the **Entry** in it.
_Avoid_: Proposed category

**Progress**:
How far the **Owner** is with what an **Entry** led to. It is open while an **Action** waits for an answer, or one of its **Tasks** or **Quick reminders** is open, or a **Repeating task** isn't stopped. Otherwise it is all done if one was completed, and has nothing to do if none was. It is worked out when asked for, never set.
_Avoid_: Entry status, state

**Task**:
Something the **Owner** wants to get done, which takes time and so needs one or more **Blocks**. It may have a deadline and an importance, and may have no duration yet, but can't be planned without one. It is open until it is completed or cancelled, or has **Lapsed**; only an open task can be edited or planned. One that isn't open is closed. A deleted task is only marked, and is no longer listed.
_Avoid_: Todo, job, action item

**Repeating task**:
Something the **Owner** wants to do every day or every week, such as daily practice. It has no time itself: each **Occurrence** is a **Task** of its own, so changing or skipping one leaves the others alone.
_Avoid_: Habit, routine, recurring task

**Lapsed**:
Said of a **Task** that a **Repeating task** added and that still needed time when the next one's day came. It is closed, so missed ones don't pile up, but it can still be completed.
_Avoid_: Missed (that is a **Block**), expired, overdue

**Activity**:
The kind of thing a **Task** is, such as "piano practice". The real times of tasks with the same activity are read together.
_Avoid_: Type, category

**Commitment**:
A fixed event the **Planner** must work around and never moves, added by the **Owner** or imported from another calendar. A weekly one can have a last day. The app calls it a fixed event when the owner added it, and an imported event otherwise.
_Avoid_: Event, meeting, appointment

**Occurrence**:
One time a **Commitment** or a **Repeating task** happens. A weekly one has one each week. One week of a weekly commitment can be skipped; editing the commitment changes every week.
_Avoid_: Instance, repeat, copy

**Imported calendar**:
A calendar kept elsewhere that the **Owner** brought in, from a file or a link. Its timed events are **Commitments** that can only be changed in the original, and happen when it says. A link is read again every hour.
_Avoid_: Subscription, feed, integration

**All-day event**:
Whole days in an **Imported calendar**, such as a birthday. It is shown in the day but blocks no time, so it is not a **Commitment**.
_Avoid_: All-day commitment

**Out of date**:
A **Day plan** that no longer holds, because a new **Commitment** overlaps one of its **Blocks**, a block breaks **Planning rules** changed since, or a block was **Missed** or **Overran**. Nothing moves until a new plan is submitted.
_Avoid_: Stale, invalid, dirty

**Planner**:
The part of the assistant that keeps tasks and **Day plans**. It checks each submitted plan and sets the **Due times** of its blocks; it does not choose the times itself (ADR 0007) and does not **Fire** reminders.
_Avoid_: Scheduler (that is the service that fires due reminders)

**Time zone**:
The one the **Owner** has chosen, in which everything is shown and which decides when a day starts. Times are kept as instants, so changing it moves no **Block**, **Reminder** or **Commitment**. Only the owner changes it: location is never read and a change is never suggested.
_Avoid_: Local time, home time zone

**Planning rules**:
What the **Owner** has set for every **Day plan**: **Planning hours**, the break between **Blocks**, and the shortest and longest block. Blocks that have started or are **Pinned** stay whatever the rules.
_Avoid_: Constraints, preferences

**Planning hours**:
When **Blocks** may be planned on a weekday, on the clock of the **Time zone**. A weekday can have none.
_Avoid_: Working hours, availability

**Block**:
A stretch of time in a **Day plan** given to one **Task**. Each block has one **Reminder**, due when it starts. A moved block is a new block.
_Avoid_: Slot, session

**Pinned**:
Said of a **Block** the **Owner** wants kept where it is: a submitted **Day plan** that moves or drops it is refused. Closing or deleting its **Task** still takes it out.
_Avoid_: Locked, fixed (a **Commitment** is fixed)

**Needs attention**:
Said of an open **Task** the **Day plans** don't cover: no time, too little time, no duration, too little time before its deadline, or a deadline that has passed. An **Occurrence** of a **Repeating task** counts only from its own day until the next one's. It is a fact about the plans, not advice.
_Avoid_: At risk, overdue

**Day plan**:
The **Blocks** chosen for one day, submitted as a whole. Closing or deleting a **Task** also takes its unstarted blocks out. Every change makes a new version. Restoring an earlier one makes another, and leaves blocks that have started as they are.
_Avoid_: Schedule, agenda

**Check-in**:
The **Owner**'s answer about a **Block** that has started or ended: done, need more time, or didn't start, and how long it really took. It can be corrected; every answer is kept and the last one counts. It moves nothing and doesn't close the **Task**.
_Avoid_: Prompt, review

**Missed**:
Said of a **Block** whose **Check-in** says that it didn't start. It gave its **Task** no time. A block without a check-in isn't missed: nothing is assumed.
_Avoid_: Skipped, overdue

**Overrun**:
A **Block** that really took so long, counted from its planned start, that it ran into another block. Using up the break isn't one.
_Avoid_: Delay, late

**Context**:
A situation the **Owner** can be in, such as "piano" or "gym", in which related **Reminders** are brought back.
_Avoid_: Mode, location, tag

**Digest**:
A scheduled summary of chosen topics sent to the **Owner**.
_Avoid_: Newsletter, briefing, feed

**History**:
The permanent list of what happened to a **Reminder**: created, **Fired**, **Snoozed**, completed or cancelled, and when. Records are only ever added.
_Avoid_: Log, audit trail, activity (an **Activity** is a kind of **Task**)
