---- MODULE Reminder ----
\* Lifecycle of one reminder, with several scheduler copies claiming due
\* reminders through a row lock (SELECT ... FOR UPDATE SKIP LOCKED).
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS Schedulers, MaxSnoozes

VARIABLES status,   \* "scheduled" | "fired" | "completed" | "cancelled"
          due,      \* has the clock reached the reminder's due time?
          version,  \* bumps on every snooze; one due time per version
          lock,     \* who holds the row lock: a scheduler or "none"
          pc,       \* each scheduler: "idle" or "claimed"
          events    \* reminder.due events emitted, as the version they fired for

vars == <<status, due, version, lock, pc, events>>

Init == /\ status = "scheduled"
        /\ due = FALSE
        /\ version = 0
        /\ lock = "none"
        /\ pc = [s \in Schedulers |-> "idle"]
        /\ events = <<>>

Open == status \in {"scheduled", "fired"}

ClockReachesDueTime == /\ ~due
                       /\ due' = TRUE
                       /\ UNCHANGED <<status, version, lock, pc, events>>

\* The poll query only sees unlocked, scheduled, due rows (SKIP LOCKED).
SchedulerClaims(s) == /\ pc[s] = "idle"
                      /\ lock = "none"
                      /\ status = "scheduled"
                      /\ due
                      /\ lock' = s
                      /\ pc' = [pc EXCEPT ![s] = "claimed"]
                      /\ UNCHANGED <<status, due, version, events>>

\* Same transaction: mark fired, write the event, commit (releases the lock).
SchedulerFires(s) == /\ pc[s] = "claimed"
                     /\ status' = "fired"
                     /\ events' = Append(events, version)
                     /\ lock' = "none"
                     /\ pc' = [pc EXCEPT ![s] = "idle"]
                     /\ UNCHANGED <<due, version>>

\* User updates also take the row lock, so they wait for a claim to commit.
YouComplete == /\ Open /\ lock = "none"
               /\ status' = "completed"
               /\ UNCHANGED <<due, version, lock, pc, events>>

YouCancel == /\ Open /\ lock = "none"
             /\ status' = "cancelled"
             /\ UNCHANGED <<due, version, lock, pc, events>>

YouSnooze == /\ Open /\ lock = "none"
             /\ version < MaxSnoozes
             /\ status' = "scheduled"
             /\ due' = FALSE
             /\ version' = version + 1
             /\ UNCHANGED <<lock, pc, events>>

Finished == /\ status \in {"completed", "cancelled"} \/ (status = "fired" /\ version = MaxSnoozes)
            /\ UNCHANGED vars

Next == \/ ClockReachesDueTime
        \/ \E s \in Schedulers : SchedulerClaims(s) \/ SchedulerFires(s)
        \/ YouComplete \/ YouCancel \/ YouSnooze
        \/ Finished

Spec == Init /\ [][Next]_vars

\* Rules
FiresAtMostOncePerDueTime ==
    \A v \in 0..MaxSnoozes : Cardinality({i \in 1..Len(events) : events[i] = v}) <= 1

NeverFiresEarly == status = "fired" => due

OneClaimAtATime == Cardinality({s \in Schedulers : pc[s] = "claimed"}) <= 1

DoneAction == (status \in {"completed", "cancelled"}) => (status' = status /\ events' = events)
DoneStaysDone == [][DoneAction]_vars
====
