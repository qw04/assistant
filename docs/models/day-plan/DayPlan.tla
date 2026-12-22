---- MODULE DayPlan ----
\* One day with one block, planned by two clients at once,
\* and the owner's check-ins on that block. The later block that an overrun
\* reaches stays put, so it needs no variable of its own.
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS Clients, MaxVersions

VARIABLES started,  \* has the clock reached the block's start?
          history,  \* where each version puts the block: "early" | "late" | "gone"
          builtOn,  \* the version that each accepted plan or restore was built on
          view,     \* the version each client last read
          seen,     \* the check-in each client saw then
          answer,   \* the latest check-in: "none" | "fine" | "missed" | "overran"
          recent    \* was it given since the day was last planned?

vars == <<started, history, builtOn, view, seen, answer, recent>>

Version == Len(history)
Place == history[Version]

\* Worked out from the check-in, never stored.
Mark(a, r) == IF r /\ a \in {"missed", "overran"} THEN a ELSE "none"
OutOfDate == Mark(answer, recent) # "none"

Init == /\ started = FALSE
        /\ history = <<"early">>
        /\ builtOn = <<>>
        /\ view = [c \in Clients |-> 1]
        /\ seen = [c \in Clients |-> "none"]
        /\ answer = "none"
        /\ recent = FALSE

BlockStarts == /\ ~started /\ Place # "gone"
               /\ started' = TRUE
               /\ UNCHANGED <<history, builtOn, view, seen, answer, recent>>

ClientReads(c) == /\ view[c] # Version \/ seen[c] # answer
                  /\ view' = [view EXCEPT ![c] = Version]
                  /\ seen' = [seen EXCEPT ![c] = answer]
                  /\ UNCHANGED <<started, history, builtOn, answer, recent>>

\* The owner's lock is held from the version check to the save, so this is one step.
Save(c, place) == /\ view[c] = Version
                  /\ Version < MaxVersions
                  /\ place # Place \/ OutOfDate  \* otherwise it changes nothing
                  /\ history' = Append(history, place)
                  /\ builtOn' = Append(builtOn, [version |-> view[c], seen |-> seen[c]])
                  /\ recent' = FALSE
                  /\ UNCHANGED <<started, view, seen, answer>>

\* A plan that changes a started block is refused.
ClientSubmits(c) == \E place \in {"early", "late", "gone"} :
                        /\ started => place = Place
                        /\ Save(c, place)

\* A started block stays where it is, whatever the earlier version says.
ClientRestores(c) == \E v \in 1..(Version - 1) :
                         Save(c, IF started THEN Place ELSE history[v])

\* Closing the task writes a version without looking at the day again.
YouCloseTheTask == /\ ~started /\ Place # "gone"
                   /\ Version < MaxVersions
                   /\ history' = Append(history, "gone")
                   /\ UNCHANGED <<started, builtOn, view, seen, answer, recent>>

\* If the answer changes whether the plan holds, it makes a version with the same block.
YouCheckIn(a) == /\ started
                 /\ answer # a
                 /\ answer' = a
                 /\ recent' = TRUE
                 /\ IF Mark(a, TRUE) = Mark(answer, recent)
                    THEN history' = history
                    ELSE Version < MaxVersions /\ history' = Append(history, Place)
                 /\ UNCHANGED <<started, builtOn, view, seen>>

Finished == (started \/ Place = "gone") /\ UNCHANGED vars

Next == \/ BlockStarts
        \/ \E c \in Clients : ClientReads(c) \/ ClientSubmits(c) \/ ClientRestores(c)
        \/ YouCloseTheTask
        \/ \E a \in {"fine", "missed", "overran"} : YouCheckIn(a)
        \/ Finished

Spec == Init /\ [][Next]_vars

\* Rules
OnePlanPerVersion ==
    \A v \in 1..MaxVersions : Cardinality({i \in 1..Len(builtOn) : builtOn[i].version = v}) <= 1

NoAnswerBeforeItStarts == answer # "none" => started

StartedBlockStays == [][started => history'[Len(history')] = Place]_vars

VersionsAreOnlyAdded == [][SubSeq(history', 1, Version) = history]_vars

OnlyAPlanOrACorrectionSettlesIt ==
    [][(OutOfDate /\ ~OutOfDate') => (Len(builtOn') > Len(builtOn) \/ answer' # answer)]_vars

\* Whoever settles a miss or an overrun had seen it.
NobodySettlesItUnseen ==
    [][(OutOfDate /\ Len(builtOn') > Len(builtOn)) => builtOn'[Len(builtOn')].seen = answer]_vars
====
