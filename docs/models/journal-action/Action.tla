---- MODULE Action ----
\* The life of one action found in a journal entry. The owner answers it, or a reading
\* adds it without asking, from two devices, which can both be at it at once and can
\* crash or retry at any step. The answer is saved in the journal's schema and the task
\* or reminder in another (ADR 0002), so the two can't be saved together.
EXTENDS Naturals, Sequences

CONSTANTS Devices,
          Answers,    \* what the owner may confirm, changes included
          Suggested   \* the one of them that the action was added with

VARIABLES status,   \* "waiting" | "confirming" | "confirmed" | "undoing" | "dismissed" | "replaced"
          answer,   \* what was confirmed, or "none"
          made,     \* the tasks or reminders made from it, as the answer each was made with
          removed,  \* has an undo taken back what was made?
          edited,   \* has the owner since changed what was made?
          entry,    \* "kept" | "deleted"
          pc        \* each device: "idle", "answered" (saved, nothing made by it), "made",
                    \* "undoing" (saved, nothing taken back by it) or "removed"

vars == <<status, answer, made, removed, edited, entry, pc>>

Init == /\ status = "waiting"
        /\ answer = "none"
        /\ made = <<>>
        /\ removed = FALSE
        /\ edited = FALSE
        /\ entry = "kept"
        /\ pc = [d \in Devices |-> "idle"]

\* First transaction: save the answer. A retry must give the same one.
YouConfirm(d, a) == /\ pc[d] = "idle"
                    /\ \/ status = "waiting" /\ entry = "kept"
                       \/ status = "confirming" /\ answer = a
                    /\ status' = "confirming"
                    /\ answer' = a
                    /\ pc' = [pc EXCEPT ![d] = "answered"]
                    /\ UNCHANGED <<made, removed, edited, entry>>

\* The same without details: confirm what the action holds now, whoever saved it.
YouConfirmAsItIs(d) == YouConfirm(d, IF status = "waiting" THEN Suggested ELSE answer)

\* A reading that adds it without asking saves the same, and only while it waits.
ReadingAddsIt(d) == status = "waiting" /\ YouConfirm(d, Suggested)

\* Second transaction, in the other schema. The id comes from the action, so if
\* it is there already nothing is added, even if the owner has changed it since. Two
\* answers may be a task and a reminder, which are in different tables, so only one
\* made with the same answer counts as there already.
Make(d) == /\ pc[d] = "answered"
           /\ made' = IF \E i \in 1..Len(made) : made[i] = answer
                       THEN made ELSE Append(made, answer)
           /\ pc' = [pc EXCEPT ![d] = "made"]
           /\ UNCHANGED <<status, answer, removed, edited, entry>>

\* Third transaction: note that it was made. It is refused once an undo has begun.
Finish(d) == /\ pc[d] = "made"
             /\ status' = IF status = "confirming" THEN "confirmed" ELSE status
             /\ pc' = [pc EXCEPT ![d] = "idle"]
             /\ UNCHANGED <<answer, made, removed, edited, entry>>

\* Undoing takes three transactions as well, whoever confirmed it.
YouUndo(d) == /\ pc[d] = "idle"
              /\ status \in {"confirmed", "undoing"}
              /\ status' = "undoing"
              /\ pc' = [pc EXCEPT ![d] = "undoing"]
              /\ UNCHANGED <<answer, made, removed, edited, entry>>

\* The task is marked as deleted or the reminder as cancelled. Its id stays taken, so a
\* slow Make can't bring it back.
Remove(d) == /\ pc[d] = "undoing"
             /\ removed' = TRUE
             /\ pc' = [pc EXCEPT ![d] = "removed"]
             /\ UNCHANGED <<status, answer, made, edited, entry>>

FinishUndo(d) == /\ pc[d] = "removed"
                 /\ status' = "dismissed"
                 /\ pc' = [pc EXCEPT ![d] = "idle"]
                 /\ UNCHANGED <<answer, made, removed, edited, entry>>

Crash(d) == /\ pc[d] # "idle"
            /\ pc' = [pc EXCEPT ![d] = "idle"]
            /\ UNCHANGED <<status, answer, made, removed, edited, entry>>

YouDismiss == /\ status = "waiting"
              /\ status' = "dismissed"
              /\ UNCHANGED <<answer, made, removed, edited, entry, pc>>

\* A newer reading no longer has it. A deleted entry can't be read.
ReadingReplacesIt == /\ status = "waiting" /\ entry = "kept"
                     /\ status' = "replaced"
                     /\ UNCHANGED <<answer, made, removed, edited, entry, pc>>

YouEditWhatWasMade == /\ made # <<>> /\ ~edited /\ ~removed
                      /\ edited' = TRUE
                      /\ UNCHANGED <<status, answer, made, removed, entry, pc>>

YouDeleteTheEntry == /\ entry = "kept"
                     /\ entry' = "deleted"
                     /\ UNCHANGED <<status, answer, made, removed, edited, pc>>

Finished == /\ status \in {"confirmed", "dismissed", "replaced"}
            /\ UNCHANGED vars

Next == \/ \E d \in Devices, a \in Answers : YouConfirm(d, a)
        \/ \E d \in Devices : YouConfirmAsItIs(d) \/ ReadingAddsIt(d) \/ Make(d) \/ Finish(d)
        \/ \E d \in Devices : YouUndo(d) \/ Remove(d) \/ FinishUndo(d) \/ Crash(d)
        \/ YouDismiss \/ ReadingReplacesIt \/ YouEditWhatWasMade \/ YouDeleteTheEntry
        \/ Finished

Spec == Init /\ [][Next]_vars

\* Rules
NeverASecondOne == Len(made) <= 1

ConfirmedMeansMade == status = "confirmed" => made = <<answer>> /\ ~removed

DismissedLeavesNothing == status \in {"dismissed", "replaced"} => made = <<>> \/ removed

OnlyWhatWasConfirmed == made # <<>> => made = <<answer>>

AnsweredOnceAction ==
    /\ status # "waiting" => answer' = answer
    /\ status \in {"dismissed", "replaced"} => status' = status
    /\ status = "confirming" => status' \in {"confirming", "confirmed"}
    /\ status = "confirmed" => status' \in {"confirmed", "undoing"}
    /\ status = "undoing" => status' \in {"undoing", "dismissed"}
AnsweredOnce == [][AnsweredOnceAction]_vars

\* However it crashed, an idle device can always do the same again, without details.
RetryCanFinish == \A d \in Devices : pc[d] = "idle" =>
    /\ status = "confirming" => ENABLED YouConfirmAsItIs(d)
    /\ status = "undoing" => ENABLED YouUndo(d)
====
