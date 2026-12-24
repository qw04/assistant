import asyncio
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date, datetime
from typing import Annotated, Any, Final
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status

from assistant_journal.store import EntryIdConflictError
from assistant_planner.checking import PlannedBlock
from assistant_planner.commitments import happening
from assistant_planner.lifecycle import InvalidTaskStepError
from assistant_planner.rules import Span, whole_days
from assistant_planner.settings_store import SettingsStore
from assistant_planner.store import (
    BlockNotFoundError,
    BlockNotPlannedError,
    BlockNotStartedError,
    DayPlan,
    NewTask,
    PlannerStore,
    PlanRefusedError,
    StalePlanError,
    TaskIdConflictError,
    TaskNotFoundError,
    VersionNotFoundError,
)
from gateway.add_ons import starting_importance
from gateway.auth import Owner
from gateway.commitments import Commitments
from gateway.journal import AddOns, Journal, entry_for
from gateway.reminders import Store as Reminders
from gateway.schemas import (
    BlockOut,
    DayPlanIn,
    DayPlanOut,
    DayPlanVersionOut,
    NeedsAttentionOut,
    PlanningInputsOut,
    PlanningRulesOut,
    RestoreIn,
    TaskEditIn,
    TaskIn,
    TaskOut,
)
from gateway.slots import ask, refused

router = APIRouter(tags=["planner"])


def _planner(request: Request) -> PlannerStore:
    store: PlannerStore = request.app.state.planner
    return store


Planner = Annotated[PlannerStore, Depends(_planner)]
# The first day has no midnight on one side in some time zones, and the last weeks have no
# week after them, which working out weekly commitments needs.
Day = Annotated[date, Path(gt=date.min, lt=date(9999, 12, 1))]
RangeDay = Annotated[date, Query(gt=date.min, lt=date(9999, 12, 1))]
MAX_DAYS_AT_ONCE: Final = 42  # what a month view shows: six whole weeks

# The slot for whatever plans days later. It gets a day's inputs and returns a plan as
# data in the shape of DayPlanIn, which is checked here rather than trusted.
type DayPlanner = Callable[[PlanningInputsOut], Awaitable[object]]

_CLOSED: dict[int | str, dict[str, Any]] = {
    409: {"description": "The task is already closed or deleted, so this step makes no sense"},
}
_DROPPED: dict[int | str, dict[str, Any]] = {
    409: {"description": "The block is no longer in a day plan"},
}
_REFUSALS: dict[int | str, dict[str, Any]] = {
    409: {"description": "The day was planned again since base_version; read it and retry"},
    422: {"description": "The plan breaks a rule. Every problem is listed; nothing is saved"},
}


@router.post(
    "/tasks",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Repeat of an earlier create with the same id"}},
)
async def create_task(
    body: TaskIn,
    owner: Owner,
    planner: Planner,
    journal: Journal,
    add_ons: AddOns,
    request: Request,
    response: Response,
) -> TaskOut:
    """Add a task. It gets time once a submitted day plan includes it.

    Without an `entry_id`, a one-line entry with the task's title is made.
    """
    task_id = body.id or uuid4()
    try:
        # A repeated id needs no entry: it is a retry, or add_task refuses it.
        earlier = await planner.get_task(owner, task_id)
        entry_id = await entry_for(
            journal, owner, body.entry_id, task_id, body.title, earlier is None, _now(request)
        )
        task, created = await planner.add_task(
            owner,
            NewTask(
                id=task_id,
                entry_id=entry_id,
                title=body.title,
                duration_minutes=body.duration_minutes,
                deadline=body.deadline,
                importance=await starting_importance(
                    add_ons, owner, entry_id, body.importance, earlier
                ),
                activity=body.activity,
            ),
        )
    except EntryIdConflictError, TaskIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different task"
        ) from None
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/tasks/{task.id}"
    return TaskOut.of(task)


@router.get("/tasks")
async def list_tasks(owner: Owner, planner: Planner) -> list[TaskOut]:
    return [TaskOut.of(task) for task in await planner.list_tasks(owner)]


@router.get("/tasks/{task_id}")
async def get_task(task_id: UUID, owner: Owner, planner: Planner) -> TaskOut:
    task = await planner.get_task(owner, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "task not found")
    return TaskOut.of(task)


@router.patch("/tasks/{task_id}", responses=_CLOSED)
async def edit_task(
    task_id: UUID, body: TaskEditIn, owner: Owner, planner: Planner, request: Request
) -> TaskOut:
    """Change a task's title, duration, deadline, importance or activity.

    Its blocks stay where they are: `unplanned_minutes` and `extra_minutes` say
    how far the day plans are from the new duration.
    """
    with _task_errors():
        return TaskOut.of(
            await planner.edit_task(owner, task_id, body.to_edit(), now=_now(request))
        )


@router.post("/tasks/{task_id}/complete", responses=_CLOSED)
async def complete_task(task_id: UUID, owner: Owner, planner: Planner, request: Request) -> TaskOut:
    """Mark a task done. Its blocks that haven't started leave the day plans."""
    with _task_errors():
        return TaskOut.of(await planner.complete_task(owner, task_id, now=_now(request)))


@router.post("/tasks/{task_id}/cancel", responses=_CLOSED)
async def cancel_task(task_id: UUID, owner: Owner, planner: Planner, request: Request) -> TaskOut:
    """Give up on a task. Its blocks that haven't started leave the day plans."""
    with _task_errors():
        return TaskOut.of(await planner.cancel_task(owner, task_id, now=_now(request)))


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: UUID, owner: Owner, planner: Planner, request: Request) -> TaskOut:
    """Delete a task. It is marked, not removed, and is no longer listed.

    Its blocks that haven't started leave the day plans.
    """
    with _task_errors():
        return TaskOut.of(await planner.delete_task(owner, task_id, now=_now(request)))


@router.get("/attention")
async def list_what_needs_attention(
    owner: Owner, planner: Planner, request: Request
) -> list[NeedsAttentionOut]:
    """The open tasks that the day plans don't cover or whose deadline has passed, and why.

    They are in the order they were added. A task that a repeating one added is
    there from its own day until the next one's. A block counts as planned time even once
    it is over, unless you said that it didn't start.
    """
    return [
        NeedsAttentionOut.of(item)
        for item in await planner.needs_attention(owner, now=_now(request))
    ]


@router.post("/blocks/{block_id}/pin", responses=_DROPPED)
async def pin_block(block_id: UUID, owner: Owner, planner: Planner) -> BlockOut:
    """Keep a block where it is: a submitted plan that moves or drops it is refused.

    Completing, cancelling or deleting its task still frees it.
    """
    return await _pin(owner, planner, block_id, pinned=True)


@router.post("/blocks/{block_id}/unpin", responses=_DROPPED)
async def unpin_block(block_id: UUID, owner: Owner, planner: Planner) -> BlockOut:
    """Let submitted plans move or drop a block again."""
    return await _pin(owner, planner, block_id, pinned=False)


async def _pin(owner: str, planner: PlannerStore, block_id: UUID, pinned: bool) -> BlockOut:
    with block_errors():
        return BlockOut.of(await planner.pin_block(owner, block_id, pinned))


@contextmanager
def block_errors() -> Iterator[None]:
    """Turn domain errors about a block into HTTP answers."""
    try:
        yield
    except BlockNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "block not found") from None
    except BlockNotPlannedError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "the block is no longer in a day plan"
        ) from None
    except BlockNotStartedError:
        raise HTTPException(status.HTTP_409_CONFLICT, "the block hasn't started yet") from None


@contextmanager
def _task_errors() -> Iterator[None]:
    """Turn domain errors into HTTP answers: unknown id is 404, a forbidden step is 409."""
    try:
        yield
    except TaskNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "task not found") from exc
    except InvalidTaskStepError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


def _now(request: Request) -> datetime:
    clock: Callable[[], datetime] = request.app.state.planner_clock
    return clock()


async def _day_plan_out(
    day: date,
    owner: str,
    plan: DayPlan | None,
    planner: Planner,
    commitments: Commitments,
    reminders: Reminders,
    request: Request,
) -> DayPlanOut:
    plans = {} if plan is None else {day: plan}
    [out] = await _day_plans_out(day, day, owner, plans, planner, commitments, reminders, request)
    return out


async def _day_plans_out(
    first_day: date,
    last_day: date,
    owner: str,
    plans: Mapping[date, DayPlan],
    planner: Planner,
    commitments: Commitments,
    reminders: Reminders,
    request: Request,
) -> list[DayPlanOut]:
    """Each day as it stands now: its plan, what is fixed in it, and where they clash.

    Everything is read for all the days together, so more days take no more queries.
    """
    owner_settings: SettingsStore = request.app.state.owner_settings
    settings = await owner_settings.get(owner)
    days = whole_days(first_day, last_day, settings.zone)
    whole = Span(days[first_day].start, days[last_day].end)
    # A change of time zone can have left a block outside its day.
    near = whole.stretched_over(block.span for plan in plans.values() for block in plan.blocks)
    fixed = await commitments.during(owner, near)
    all_day = await commitments.all_day_events(owner, first_day, last_day)
    quick = await reminders.quick_reminders(owner, whole.start, whole.end)
    others = await planner.blocks_of_other_days(owner, first_day, last_day)
    now = _now(request)
    broken = await planner.broken_rules(owner, plans.values(), now)

    def out(day: date, span: Span) -> DayPlanOut:
        plan = plans.get(day)
        return DayPlanOut.of(
            day,
            settings.timezone,
            plan,
            happening(span, fixed),
            [event for event in all_day if event.first_day <= day <= event.last_day],
            plan.clashes(fixed, now) if plan else [],
            broken.get(day, []),
            [reminder for reminder in quick if span.start <= reminder.due_at < span.end],
            others[day],
        )

    answer = []
    for day, span in days.items():
        answer.append(out(day, span))
        await asyncio.sleep(0)  # full days take a while, so others are answered between them
    return answer


@router.get("/day-plans")
async def list_day_plans(
    first_day: RangeDay,
    last_day: RangeDay,
    owner: Owner,
    planner: Planner,
    commitments: Commitments,
    reminders: Reminders,
    request: Request,
) -> list[DayPlanOut]:
    """Every day from `first_day` to `last_day`, both included, for up to 42 days.

    Each day is as `/day-plans/{day}` gives it, also one with nothing planned. Something
    that goes on past midnight is in each day it touches.
    """
    if last_day < first_day:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "last_day is before first_day")
    if (last_day - first_day).days >= MAX_DAYS_AT_ONCE:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"at most {MAX_DAYS_AT_ONCE} days can be read at once",
        )
    plans = await planner.day_plans(owner, first_day, last_day)
    return await _day_plans_out(
        first_day, last_day, owner, plans, planner, commitments, reminders, request
    )


@router.get("/day-plans/{day}")
async def get_day_plan(
    day: Day,
    owner: Owner,
    planner: Planner,
    commitments: Commitments,
    reminders: Reminders,
    request: Request,
) -> DayPlanOut:
    """The current plan for a day. A day with nothing planned has version 0 and no blocks."""
    plan = await planner.day_plan(owner, day)
    return await _day_plan_out(day, owner, plan, planner, commitments, reminders, request)


@router.get("/day-plans/{day}/inputs")
async def get_planning_inputs(
    day: Day,
    owner: Owner,
    planner: Planner,
    commitments: Commitments,
    reminders: Reminders,
    request: Request,
) -> PlanningInputsOut:
    """Everything needed to plan a day.

    That is its current plan, the tasks in it, its commitments, the tasks waiting
    and the rules. A task that a repeating one added waits from its own day until the
    next one's.
    """
    owner_settings: SettingsStore = request.app.state.owner_settings
    settings = await owner_settings.get(owner)
    current = await get_day_plan(day, owner, planner, commitments, reminders, request)
    planned = {block.task_id for block in current.blocks}
    tasks = await planner.list_tasks(owner)
    return PlanningInputsOut(
        current=current,
        planned_tasks=[TaskOut.of(task) for task in tasks if task.id in planned],
        waiting_tasks=[TaskOut.of(task) for task in tasks if task.waits_on(day)],
        rules=PlanningRulesOut.of(settings.on(day)),
    )


@router.put("/day-plans/{day}", responses=_REFUSALS)
async def submit_day_plan(
    day: Day,
    body: DayPlanIn,
    owner: Owner,
    planner: Planner,
    commitments: Commitments,
    reminders: Reminders,
    request: Request,
) -> DayPlanOut:
    """Replace the whole plan for a day with the blocks you send.

    Blocks must keep to the rules in `/day-plans/{day}/inputs`, be for your
    open tasks that have a duration, not start in the past and not overlap a
    commitment. A block that has started or is pinned must be sent back unchanged;
    if a commitment now overlaps a pinned one, unpin it first. Each block gets a
    reminder at its start, and the reminders of blocks you leave out are cancelled.
    Sending the same plan again changes nothing, unless a missed block or an overrun
    made it out of date: then it says that the plan still holds.
    """
    if body.day != day:
        raise refused([{"type": "day_plan", "loc": ["body", "day"], "msg": f"must be {day}"}])
    try:
        plan = await planner.submit_day_plan(
            owner,
            day,
            body.base_version,
            [PlannedBlock(b.task_id, Span(b.starts_at, b.ends_at)) for b in body.blocks],
            now=_now(request),
        )
    except StalePlanError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except PlanRefusedError as exc:
        problems = [
            {
                "type": "day_plan",
                "loc": ["body", "blocks"] + ([] if p.index is None else [p.index]),
                "msg": p.message,
            }
            for p in exc.problems
        ]
        raise refused(problems) from None
    return await _day_plan_out(day, owner, plan, planner, commitments, reminders, request)


@router.get("/day-plans/{day}/versions")
async def list_day_plan_versions(
    day: Day, owner: Owner, planner: Planner
) -> list[DayPlanVersionOut]:
    """Every version of a day's plan, oldest first. Any of them can be restored."""
    return [DayPlanVersionOut.of(v) for v in await planner.day_plan_versions(owner, day)]


@router.post(
    "/day-plans/{day}/restore",
    responses=_REFUSALS | {404: {"description": "The day has no such version"}},
)
async def restore_day_plan(
    day: Day,
    body: RestoreIn,
    owner: Owner,
    planner: Planner,
    commitments: Commitments,
    reminders: Reminders,
    request: Request,
) -> DayPlanOut:
    """Undo changes to a day by bringing back the blocks of an earlier version.

    It makes a new version, so this can be undone too. Blocks that have started
    stay as they are, and a block whose start has passed doesn't come back. The
    result must pass the same checks as a submitted plan.
    """
    try:
        plan = await planner.restore_day_plan(
            owner,
            day,
            body.version,
            body.base_version,
            now=_now(request),
        )
    except VersionNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from None
    except StalePlanError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except PlanRefusedError as exc:
        # The caller sent no blocks, so say which one each problem is about.
        starts = [f"the block at {b.span.start.isoformat()} " for b in exc.proposed]
        raise refused(
            [
                {
                    "type": "day_plan",
                    "loc": ["body", "version"],
                    "msg": ("" if p.index is None else starts[p.index]) + p.message,
                }
                for p in exc.problems
            ]
        ) from None
    return await _day_plan_out(day, owner, plan, planner, commitments, reminders, request)


@router.post(
    "/day-plans/{day}/plan",
    responses=_REFUSALS
    | {
        502: {"description": "The planning code failed; the current plan stays"},
        503: {"description": "Nothing is plugged in to plan days"},
    },
)
async def plan_day(
    day: Day,
    owner: Owner,
    planner: Planner,
    commitments: Commitments,
    reminders: Reminders,
    request: Request,
) -> DayPlanOut:
    """Have the plugged-in day planner plan a day, and submit what it returns.

    Nothing is plugged in yet (ADR 0007), so this answers 503. A returned plan
    gets the same checks as any other.
    """
    make_plan: DayPlanner | None = request.app.state.day_planner
    if make_plan is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "nothing is set up to plan days yet"
        )
    inputs = await get_planning_inputs(day, owner, planner, commitments, reminders, request)
    submitted = await ask(make_plan, inputs, DayPlanIn, "planning", day=day.isoformat())
    return await submit_day_plan(day, submitted, owner, planner, commitments, reminders, request)
