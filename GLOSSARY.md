# Assistant

A personal assistant that captures things you want to act on, turns them into reminders, and brings them back at the right time or in the right context.

## Language

**Owner**:
The one person the assistant works for. Every **Reminder** belongs to an owner.
_Avoid_: Account, customer

**Reminder**:
Something the **Owner** wants to be told about at a **Due time**, with a title and optional notes.
_Avoid_: Task, alert, notification, todo

**Due time**:
The moment a **Reminder** should be brought to the **Owner**, stored as an instant and shown in the reminder's time zone.
_Avoid_: Deadline, alarm time

**Fire**:
What happens when a **Reminder**'s **Due time** arrives: it is claimed once and a `reminder.due` event is emitted. Firing decides; delivering is separate.
_Avoid_: Trigger, send

**Snooze**:
Moving an open **Reminder** to a later **Due time**, which lets it **Fire** again.
_Avoid_: Postpone, reschedule

**Capture**:
Something the **Owner** saved to act on later: a photo, screenshot, link, reel or journal entry. A capture can become a **Reminder**.
_Avoid_: Upload, item, post

**Context**:
A situation the **Owner** can be in, such as "piano" or "gym", in which related **Reminders** are brought back.
_Avoid_: Mode, location, tag

**Digest**:
A scheduled summary of chosen topics sent to the **Owner**.
_Avoid_: Newsletter, briefing, feed
