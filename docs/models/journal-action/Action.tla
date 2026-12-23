---- MODULE Action ----
\* The life of one action found in a journal entry. The owner answers it from two
\* devices, which can both be answering at once and can crash or retry at any step.
\* The answer is saved in the journal's schema and the task or reminder in another
\* (ADR 0002), so the two can't be saved together.
EXTENDS Naturals, Sequences

CONSTANTS Devices,
          Answers,    \* what the owner may confirm, changes included
          Suggested   \* the one of them that the action was added with

VARIABLES status,   \* "waiting" | "confirming" | "confirmed" | "dismissed"
          answer,   \* what was confirmed, or "none"
          made,     \* the tasks or reminders made from it, as the answer each was made with
          edited,   \* has the owner since changed what was made?
          entry,    \* "kept" | "deleted"
          pc        \* each device: "idle", "answered" (saved, nothing made by it) or "made"

vars == <<status, answer, made, edited, entry, pc>>

Init == /\ status = "waiting"
        /\ answer = "none"
        /\ made = <<>>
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
                    /\ UNCHANGED <<made, edited, entry>>

\* The same without details: confirm what the action holds now, whoever saved it.
YouConfirmAsItIs(d) == YouConfirm(d, IF status = "waiting" THEN Suggested ELSE answer)

\* Second transaction, in the other schema. The id comes from the action, so if
\* it is there already nothing is added, even if the owner has changed it since. Two
\* answers may be a task and a reminder, which are in different tables, so only one
\* made with the same answer counts as there already.
Make(d) == /\ pc[d] = "answered"
           /\ made' = IF \E i \in 1..Len(made) : made[i] = answer
                       THEN made ELSE Append(made, answer)
           /\ pc' = [pc EXCEPT ![d] = "made"]
           /\ UNCHANGED <<status, answer, edited, entry>>

\* Third transaction: note that it was made.
Finish(d) == /\ pc[d] = "made"
             /\ status' = "confirmed"
             /\ pc' = [pc EXCEPT ![d] = "idle"]
             /\ UNCHANGED <<answer, made, edited, entry>>

Crash(d) == /\ pc[d] # "idle"
            /\ pc' = [pc EXCEPT ![d] = "idle"]
            /\ UNCHANGED <<status, answer, made, edited, entry>>

YouDismiss == /\ status = "waiting"
              /\ status' = "dismissed"
              /\ UNCHANGED <<answer, made, edited, entry, pc>>

YouEditWhatWasMade == /\ made # <<>> /\ ~edited
                      /\ edited' = TRUE
                      /\ UNCHANGED <<status, answer, made, entry, pc>>

YouDeleteTheEntry == /\ entry = "kept"
                     /\ entry' = "deleted"
                     /\ UNCHANGED <<status, answer, made, edited, pc>>

Finished == /\ status \in {"confirmed", "dismissed"}
            /\ UNCHANGED vars

Next == \/ \E d \in Devices, a \in Answers : YouConfirm(d, a)
        \/ \E d \in Devices : YouConfirmAsItIs(d) \/ Make(d) \/ Finish(d) \/ Crash(d)
        \/ YouDismiss \/ YouEditWhatWasMade \/ YouDeleteTheEntry
        \/ Finished

Spec == Init /\ [][Next]_vars

\* Rules
NeverASecondOne == Len(made) <= 1

ConfirmedMeansMade == status = "confirmed" => made = <<answer>>

DismissedMakesNothing == status = "dismissed" => made = <<>>

OnlyWhatWasConfirmed == made # <<>> => made = <<answer>>

AnsweredOnceAction ==
    /\ status # "waiting" => answer' = answer
    /\ status \in {"confirmed", "dismissed"} => status' = status
    /\ status = "confirming" => status' \in {"confirming", "confirmed"}
AnsweredOnce == [][AnsweredOnceAction]_vars

\* However it crashed, an idle device can always confirm again, without details.
RetryCanFinish == status = "confirming" =>
    \A d \in Devices : pc[d] = "idle" => ENABLED YouConfirmAsItIs(d)
====
