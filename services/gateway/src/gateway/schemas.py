import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, time
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    SecretStr,
    model_validator,
)

from assistant_accounts.sign_ins import SignIn
from assistant_journal import actions as journal_actions
from assistant_journal.actions import Action
from assistant_journal.add_ons import AddOnSwitch
from assistant_journal.categories import Category
from assistant_journal.images import Image
from assistant_journal.lifecycle import ActionStatus, SuggestionStatus
from assistant_journal.models import EntryKind
from assistant_journal.models import Importance as ActionImportance
from assistant_journal.readings import EntryFindings, FoundAction, Reading
from assistant_journal.settings import JournalSettings
from assistant_journal.store import Entry
from assistant_journal.suggestions import CategorySuggestion
from assistant_planner.attention import AttentionReason
from assistant_planner.calendars import Calendar
from assistant_planner.check_ins import Answer, CheckIn, Outcome, RealTime
from assistant_planner.checking import OtherDayBlock
from assistant_planner.commitments import (
    MAX_CLASHES,
    MAX_IN_DAY,
    AllDayEvent,
    CalendarSource,
    Commitment,
    CommitmentEdit,
    Occurrence,
    Repeat,
    first_of_day,
)
from assistant_planner.lifecycle import Importance, TaskStatus
from assistant_planner.repeating import RepeatingTask, TaskRepeat
from assistant_planner.rules import DayRules, Hours, Weekday
from assistant_planner.settings import PlannerSettings, is_timezone
from assistant_planner.settings_store import RulesEdit
from assistant_planner.store import (
    Block,
    DayPlan,
    DayPlanVersion,
    NeedsAttention,
    Overrun,
    PlanReason,
    Task,
    TaskEdit,
)
from assistant_reminders.lifecycle import HistoryAction, ReminderStatus
from assistant_reminders.store import HistoryRecord, Reminder


def _in_future(value: datetime) -> datetime:
    if value <= datetime.now(UTC):
        raise ValueError("must be in the future")
    return value


def _storable(value: str) -> str:
    if "\x00" in value:
        raise ValueError("must not contain a NUL character")  # Postgres can't store one
    return value


def _in_utc(value: datetime) -> datetime:
    try:
        instant = value.astimezone(UTC)
    except OverflowError:
        raise ValueError("is too far from today") from None
    # The database driver stores these two as infinity and reads them back without a time zone.
    if instant in (datetime.min.replace(tzinfo=UTC), datetime.max.replace(tzinfo=UTC)):
        raise ValueError("is too far from today")
    return instant


UtcInstant = Annotated[AwareDatetime, AfterValidator(_in_utc)]
Storable = Annotated[str, AfterValidator(_storable)]


class ReminderIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    due_at: AwareDatetime
    entry_id: UUID | None = Field(
        default=None, description="The journal entry it comes from; left out, it has none"
    )


class SnoozeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    until: Annotated[AwareDatetime, AfterValidator(_in_future)]


class ReminderOut(BaseModel):
    id: UUID
    title: str
    notes: str | None
    due_at: datetime
    status: ReminderStatus
    fired_at: datetime | None
    created_at: datetime
    block_id: UUID | None = Field(description="The block this announces; null for a quick reminder")
    entry_id: UUID | None = Field(
        description="The journal entry a quick reminder comes from; null if it has none"
    )

    @classmethod
    def of(cls, reminder: Reminder) -> ReminderOut:
        return cls(
            id=reminder.id,
            title=reminder.title,
            notes=reminder.notes,
            due_at=reminder.due_at,
            status=reminder.status,
            fired_at=reminder.fired_at,
            created_at=reminder.created_at,
            block_id=reminder.block_id,
            entry_id=reminder.entry_id,
        )


class HistoryRecordOut(BaseModel):
    action: HistoryAction
    occurred_at: datetime
    due_at: datetime = Field(
        description="The due time once the action was done; for a snooze, the new one"
    )

    @classmethod
    def of(cls, record: HistoryRecord) -> HistoryRecordOut:
        return cls(action=record.action, occurred_at=record.occurred_at, due_at=record.due_at)


def _composed(value: str) -> str:
    """So that an é typed as one character or as two is the same."""
    return unicodedata.normalize("NFC", value)


def _single_spaced(value: object) -> object:
    return " ".join(value.split()) if isinstance(value, str) else value


CategoryName = Annotated[
    Storable,
    Field(min_length=1, max_length=50),
    AfterValidator(_composed),
    BeforeValidator(_single_spaced),
]
EntryText = Annotated[Storable, Field(min_length=1, max_length=20_000)]


class EntryIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: UUID | None = Field(default=None, description="Send your own id to make retries safe")
    text: EntryText


class EntryEditIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: EntryText


class EntryCategoriesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_ids: list[UUID] = Field(
        max_length=100, description="Every category it should be in; an empty list for none"
    )


class CategoryRenameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CategoryName


class CategoryIn(CategoryRenameIn):
    id: UUID | None = Field(default=None, description="Send your own id to make retries safe")


class CategoryOut(BaseModel):
    id: UUID
    name: str
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def of(cls, category: Category) -> CategoryOut:
        return cls(
            id=category.id,
            name=category.name,
            created_at=category.created_at,
            change_number=category.change_number,
            deleted_at=category.deleted_at,
        )


class ListedCategoryOut(CategoryOut):
    entry_count: int = Field(
        description="How many entries `category_id` lists for it, those of quick tasks included. "
        "A change to this isn't a change to the category, so its change_number stays"
    )


class EntryCategoryOut(BaseModel):
    """A category that an entry is in."""

    id: UUID
    name: str


class ImageOut(BaseModel):
    id: UUID
    media_type: str
    size_bytes: int
    created_at: datetime
    deleted_at: datetime | None

    @classmethod
    def of(cls, image: Image) -> ImageOut:
        return cls(
            id=image.id,
            media_type=image.format.media_type,
            size_bytes=image.size_bytes,
            created_at=image.created_at,
            deleted_at=image.deleted_at,
        )


class EntryOut(BaseModel):
    id: UUID
    kind: EntryKind = Field(
        description="quick for the one line made for a task or repeating task added directly"
    )
    text: str
    text_version: int = Field(description="Starts at 1 and goes up each time the text changes")
    categories: list[EntryCategoryOut] = Field(description="Those it is in, by name")
    filed_by_owner: bool = Field(
        description="Whether you set its categories, so that reading it leaves them alone"
    )
    images: list[ImageOut] = Field(description="In the order they were added")
    add_ons: dict[str, dict[str, JsonValue]] = Field(
        description="What each add-on that is on holds for it, by the add-on's name. "
        "A change to this isn't a change to the entry, so its change_number stays",
        examples=[{"priority": {"level": "high"}}],
    )
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def of(cls, entry: Entry, add_ons: Mapping[str, BaseModel]) -> EntryOut:
        return cls(
            id=entry.id,
            kind=entry.kind,
            text=entry.text,
            text_version=entry.text_version,
            categories=[EntryCategoryOut(id=c.id, name=c.name) for c in entry.categories],
            filed_by_owner=entry.filed_by_owner,
            images=[ImageOut.of(image) for image in entry.images],
            add_ons={name: value.model_dump(mode="json") for name, value in add_ons.items()},
            created_at=entry.created_at,
            change_number=entry.change_number,
            deleted_at=entry.deleted_at,
        )


class AddOnSwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool = Field(description="Turning it off hides its fields and sorting, and keeps its data")


class AddOnOut(BaseModel):
    name: str
    on: bool

    @classmethod
    def of(cls, switch: AddOnSwitch) -> AddOnOut:
        return cls(name=switch.name, on=switch.on)


Title = Annotated[Storable, Field(min_length=1, max_length=200)]


ActivityName = Annotated[
    Storable, Field(min_length=1, max_length=100), BeforeValidator(_single_spaced)
]
TaskMinutes = Annotated[int, Field(ge=1, le=6000)]


class TaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: UUID | None = Field(default=None, description="Send your own id to make retries safe")
    title: Title
    duration_minutes: TaskMinutes | None = Field(
        default=None, description="Leave out if you don't know yet; it can't be planned until set"
    )
    deadline: UtcInstant | None = None
    importance: Importance | None = Field(
        default=None, description="Left out, it is the priority of the entry it comes from"
    )
    activity: ActivityName | None = Field(
        default=None, description='The kind of thing it is, such as "piano practice"'
    )
    entry_id: UUID | None = Field(
        default=None, description="The entry it comes from; left out, a one-line entry is made"
    )


class TaskDetails(BaseModel):
    """What an action's task is made with. Everything but the title can come later."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["task"]
    title: Title
    duration_minutes: TaskMinutes | None = None
    deadline: UtcInstant | None = None
    importance: ActionImportance | None = Field(
        default=None, description="Left out, it is the priority of the entry it comes from"
    )
    activity: ActivityName | None = None

    def to_details(self) -> journal_actions.TaskDetails:
        return journal_actions.TaskDetails(**self.model_dump(exclude={"kind"}))


class ReminderDetails(BaseModel):
    """What an action's quick reminder is made with."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["reminder"]
    title: Title
    notes: Annotated[Storable, Field(max_length=4000)] | None = None
    due_at: UtcInstant

    def to_details(self) -> journal_actions.ReminderDetails:
        return journal_actions.ReminderDetails(**self.model_dump(exclude={"kind"}))


type ActionDetails = Annotated[TaskDetails | ReminderDetails, Field(discriminator="kind")]


def _action_details(details: journal_actions.ActionDetails) -> TaskDetails | ReminderDetails:
    if isinstance(details, journal_actions.TaskDetails):
        return TaskDetails(kind="task", **asdict(details))
    return ReminderDetails(kind="reminder", **asdict(details))


class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: UUID | None = Field(default=None, description="Send your own id to make retries safe")
    sentence: EntryText = Field(description="The words it comes from, exactly as in the entry")
    details: ActionDetails


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    details: ActionDetails | None = Field(
        default=None,
        description="All the details as you want them, of either kind; "
        "left out, those the action holds now are used",
    )


class ActionOut(BaseModel):
    id: UUID
    entry_id: UUID
    sentence: str
    details: ActionDetails = Field(description="As suggested, or once confirmed, as you wanted")
    status: ActionStatus = Field(
        description="confirming or undoing if that was cut short: do the same again to finish. "
        "replaced if a newer reading of the entry no longer has it"
    )
    added_without_asking: bool = Field(
        description="Whether a reading added it without waiting for your answer"
    )
    made_id: UUID | None = Field(
        description="The task or reminder it became, as `details.kind` says; null until confirmed"
    )
    created_at: datetime
    change_number: int

    @classmethod
    def of(cls, action: Action) -> ActionOut:
        return cls(
            id=action.id,
            entry_id=action.entry_id,
            sentence=action.sentence,
            details=_action_details(action.details),
            status=action.status,
            added_without_asking=action.added_without_asking,
            made_id=action.made_id if action.status is ActionStatus.CONFIRMED else None,
            created_at=action.created_at,
            change_number=action.change_number,
        )


class FoundActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    sentence: EntryText = Field(description="The words it comes from, exactly as in the entry")
    details: ActionDetails
    add_now: bool = Field(
        description="True to make its task or reminder without asking; false to ask first"
    )


class ReadingIn(BaseModel):
    """A whole reading of one entry, whoever made it."""

    model_config = ConfigDict(extra="forbid")

    text_version: int = Field(ge=1, description="The entry's `text_version` when you read it")
    category_ids: list[UUID] = Field(
        max_length=100, description="Every category of the owner's that the entry belongs in"
    )
    new_categories: list[CategoryName] = Field(
        max_length=20, description="Names to suggest for the owner's list"
    )
    actions: list[FoundActionIn] = Field(
        max_length=100, description="Everything in the entry that may need doing"
    )

    def to_reading(self) -> Reading:
        return Reading(
            text_version=self.text_version,
            category_ids=self.category_ids,
            new_categories=self.new_categories,
            actions=[
                FoundAction(a.sentence, a.details.to_details(), a.add_now) for a in self.actions
            ],
        )


class CategorySuggestionOut(BaseModel):
    """A new category that a reading suggests."""

    id: UUID
    entry_id: UUID
    name: str
    status: SuggestionStatus = Field(
        description="replaced if a newer reading of the entry no longer suggests it"
    )
    category_id: UUID | None = Field(description="The category it became; null until accepted")
    created_at: datetime
    change_number: int

    @classmethod
    def of(cls, suggestion: CategorySuggestion) -> CategorySuggestionOut:
        return cls(
            id=suggestion.id,
            entry_id=suggestion.entry_id,
            name=suggestion.name,
            status=suggestion.status,
            category_id=suggestion.category_id,
            created_at=suggestion.created_at,
            change_number=suggestion.change_number,
        )


class EntryFindingsOut(BaseModel):
    """An entry with what was found in it, answered or not, but nothing that was replaced."""

    entry: EntryOut
    actions: list[ActionOut] = Field(description="Those added by hand too, oldest first")
    suggested_categories: list[CategorySuggestionOut]

    @classmethod
    def of(cls, findings: EntryFindings, entry: EntryOut) -> EntryFindingsOut:
        return cls(
            entry=entry,
            actions=[ActionOut.of(action) for action in findings.actions],
            suggested_categories=[CategorySuggestionOut.of(s) for s in findings.suggestions],
        )


class SavedReadingOut(EntryFindingsOut):
    left_out: list[int] = Field(
        description="The places in `actions` of those not saved, because their sentence has an "
        "action you answered or added by hand, or one added without asking"
    )


class ReadingInputsOut(EntryFindingsOut):
    """Everything needed to read one entry."""

    categories: list[CategoryOut] = Field(description="The owner's whole list, by name")
    activities: list[str] = Field(
        description="Those the owner's tasks have, so that the same one gets the same name"
    )
    timezone: str = Field(description='The one that "tomorrow at nine" is meant in')
    always_ask: bool = Field(description="If true, every action waits, whatever its `add_now`")


class TaskEditIn(BaseModel):
    """What to change about a task. A field you leave out stays as it is.

    Send null to remove the deadline, the importance or the activity.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: Title | None = None
    duration_minutes: TaskMinutes | None = None
    deadline: UtcInstant | None = None
    importance: Importance | None = None
    activity: ActivityName | None = None

    @model_validator(mode="after")
    def _changes_something(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("send at least one field to change")
        for name in self.model_fields_set & {"title", "duration_minutes"}:
            if getattr(self, name) is None:
                raise ValueError(f"{name} can't be null")
        return self

    def to_edit(self) -> TaskEdit:
        edit: TaskEdit = {}
        if self.title is not None:
            edit["title"] = self.title
        if self.duration_minutes is not None:
            edit["duration_minutes"] = self.duration_minutes
        if "deadline" in self.model_fields_set:
            edit["deadline"] = self.deadline
        if "importance" in self.model_fields_set:
            edit["importance"] = self.importance
        if "activity" in self.model_fields_set:
            edit["activity"] = self.activity
        return edit


class TaskOut(BaseModel):
    id: UUID
    entry_id: UUID
    title: str
    duration_minutes: int | None = Field(description="Null while it isn't known yet")
    deadline: datetime | None
    importance: Importance | None
    activity: str | None
    repeating_task_id: UUID | None = Field(description="The repeating task that added it, if any")
    occurs_on: date | None = Field(description="The day it is for, if a repeating task added it")
    next_on: date | None = Field(
        description="The day the next one is for: if this one still needs time then, it lapses"
    )
    status: TaskStatus
    unplanned_minutes: int | None = Field(
        description="Time that is in no day plan yet; 0 once the task is closed or deleted, "
        "null while an open task has no duration"
    )
    extra_minutes: int | None = Field(
        description="Time in day plans beyond the duration; 0 once the task is closed or deleted, "
        "null while an open task has no duration"
    )
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def of(cls, task: Task) -> TaskOut:
        return cls(
            id=task.id,
            entry_id=task.entry_id,
            title=task.title,
            duration_minutes=task.duration_minutes,
            deadline=task.deadline,
            importance=task.importance,
            activity=task.activity,
            repeating_task_id=task.repeating_task_id,
            occurs_on=task.occurs_on,
            next_on=task.next_on,
            status=task.status,
            unplanned_minutes=task.unplanned_minutes,
            extra_minutes=task.extra_minutes,
            created_at=task.created_at,
            change_number=task.change_number,
            deleted_at=task.deleted_at,
        )


def _clock_time(value: time) -> time:
    if value.tzinfo is not None:
        raise ValueError("must have no time zone: it is read on your own clock")
    if value.second or value.microsecond:
        raise ValueError("must be a whole minute")
    return value


class RepeatingTaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: UUID | None = Field(default=None, description="Send your own id to make retries safe")
    title: Title
    repeats: TaskRepeat
    first_day: date = Field(
        lt=date(9999, 12, 1),
        description="The first day to have one; a weekly task keeps to its weekday. "
        "Days already past get none",
    )
    duration_minutes: TaskMinutes | None = Field(
        default=None, description="Leave out if you don't know yet; none can be planned until set"
    )
    deadline_time: Annotated[time, AfterValidator(_clock_time)] | None = Field(
        default=None, description="Each one's deadline, on your clock on its own day"
    )
    importance: Importance | None = Field(
        default=None, description="Left out, it is the priority of the entry it comes from"
    )
    activity: ActivityName | None = Field(
        default=None, description='The kind of thing it is, such as "piano practice"'
    )
    entry_id: UUID | None = Field(
        default=None, description="The entry it comes from; left out, a one-line entry is made"
    )


class RepeatingTaskOut(BaseModel):
    id: UUID
    entry_id: UUID
    title: str
    repeats: TaskRepeat
    first_day: date
    duration_minutes: int | None
    deadline_time: time | None
    importance: Importance | None
    activity: str | None
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def of(cls, repeating: RepeatingTask) -> RepeatingTaskOut:
        return cls(
            id=repeating.id,
            entry_id=repeating.entry_id,
            title=repeating.title,
            repeats=repeating.repeats,
            first_day=repeating.first_day,
            duration_minutes=repeating.duration_minutes,
            deadline_time=repeating.deadline_time,
            importance=repeating.importance,
            activity=repeating.activity,
            created_at=repeating.created_at,
            change_number=repeating.change_number,
            deleted_at=repeating.deleted_at,
        )


class NeedsAttentionOut(BaseModel):
    task: TaskOut
    reasons: list[AttentionReason] = Field(
        description="no_duration: it can't be planned until it has one. no_time or "
        "too_little_time: the day plans give it none or only part of its duration. "
        "misses_deadline: the deadline has passed, or less than its duration is planned before it"
    )

    @classmethod
    def of(cls, item: NeedsAttention) -> NeedsAttentionOut:
        return cls(task=TaskOut.of(item.task), reasons=list(item.reasons))


class CheckInIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Outcome
    actual_minutes: int | None = Field(
        default=None,
        ge=1,
        le=24 * 60,
        description="How long it really took; required unless it didn't start",
    )

    @model_validator(mode="after")
    def _has_minutes_if_it_started(self) -> Self:
        self.to_answer()  # refuses the combinations that make no sense
        return self

    def to_answer(self) -> Answer:
        return Answer(self.outcome, self.actual_minutes)


class CheckInOut(BaseModel):
    outcome: Outcome
    actual_minutes: int | None = Field(description="Null if it didn't start")
    recorded_at: datetime
    change_number: int

    @classmethod
    def of(cls, check_in: CheckIn) -> CheckInOut:
        return cls(
            outcome=check_in.outcome,
            actual_minutes=check_in.actual_minutes,
            recorded_at=check_in.recorded_at,
            change_number=check_in.change_number,
        )


class RealTimeOut(BaseModel):
    block_id: UUID
    task_id: UUID
    title: str
    starts_at: datetime = Field(description="When it was planned to start")
    planned_minutes: int
    actual_minutes: int
    outcome: Outcome

    @classmethod
    def of(cls, real: RealTime) -> RealTimeOut:
        return cls(
            block_id=real.block_id,
            task_id=real.task_id,
            title=real.title,
            starts_at=real.starts_at,
            planned_minutes=real.planned_minutes,
            actual_minutes=real.actual_minutes,
            outcome=real.outcome,
        )


class BlockOut(BaseModel):
    id: UUID
    task_id: UUID
    title: str
    starts_at: datetime
    ends_at: datetime
    pinned: bool = Field(description="A submitted plan must keep this block as it is")
    check_in: CheckInOut | None = Field(description="What you last said happened to it")
    planned_minutes: int
    minutes_over: int | None = Field(
        description="How much longer it really took than planned; below 0 if it was quicker. "
        "Null if it didn't start or has no check-in"
    )
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def of(cls, block: Block) -> BlockOut:
        return cls(
            id=block.id,
            task_id=block.task_id,
            title=block.title,
            starts_at=block.starts_at,
            ends_at=block.ends_at,
            pinned=block.pinned,
            check_in=None if block.check_in is None else CheckInOut.of(block.check_in),
            planned_minutes=block.span.minutes,
            minutes_over=block.minutes_over,
            change_number=block.change_number,
            deleted_at=block.deleted_at,
        )


class BlockIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: UUID
    starts_at: UtcInstant
    ends_at: UtcInstant


class DayPlanIn(BaseModel):
    """A whole plan for one day, whoever made it."""

    model_config = ConfigDict(extra="forbid")

    day: date
    base_version: int = Field(
        ge=0, description="The day plan's version when you read it; 0 if nothing was planned"
    )
    blocks: list[BlockIn] = Field(
        max_length=200, description="Every block of the day, including ones that stay as they are"
    )


class RestoreIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1, description="The version whose blocks to bring back")
    base_version: int = Field(ge=0, description="The day plan's version when you read it")


class DayPlanVersionOut(BaseModel):
    version: int
    reason: PlanReason
    created_at: datetime
    blocks: list[BlockOut]

    @classmethod
    def of(cls, version: DayPlanVersion) -> DayPlanVersionOut:
        return cls(
            version=version.version,
            reason=version.reason,
            created_at=version.created_at,
            blocks=[BlockOut.of(block) for block in version.blocks],
        )


def _in_supported_years(value: datetime) -> datetime:
    if not 1970 <= value.year < 2200:  # room to shift it between time zones and add weeks
        raise ValueError("is too far from today")
    return value


CommitmentInstant = Annotated[UtcInstant, AfterValidator(_in_supported_years)]


class CommitmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: UUID | None = Field(default=None, description="Send your own id to make retries safe")
    title: Title
    starts_at: CommitmentInstant = Field(description="For a repeating one, its first start")
    ends_at: CommitmentInstant
    repeats: Repeat | None = Field(
        default=None,
        description="Left out, it happens once. Repeats keep to the clock you use when adding it",
    )
    last_day: date | None = Field(
        default=None,
        description="Only for a repeating one, on that same clock: it happens on this day if "
        "it falls on it, and never after. Left out, it has no end",
    )


class CommitmentEditIn(BaseModel):
    """What to change about a commitment. A field you leave out stays as it is.

    Send null for `repeats` to make it happen once, or for `last_day` to give it no end.
    One that becomes weekly keeps to the clock you use then.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: Title | None = None
    starts_at: CommitmentInstant | None = Field(
        default=None, description="For a repeating one, its first start, which moves every week"
    )
    ends_at: CommitmentInstant | None = None
    repeats: Repeat | None = None
    last_day: date | None = None

    @model_validator(mode="after")
    def _changes_something(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("send at least one field to change")
        for name in ("title", "starts_at", "ends_at"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} can't be null")
        return self

    def to_edit(self) -> CommitmentEdit:
        edit: CommitmentEdit = {}
        if self.title is not None:
            edit["title"] = self.title
        if self.starts_at is not None:
            edit["starts_at"] = self.starts_at
        if self.ends_at is not None:
            edit["ends_at"] = self.ends_at
        if "repeats" in self.model_fields_set:
            edit["repeats"] = self.repeats
        if "last_day" in self.model_fields_set:
            edit["last_day"] = self.last_day
        return edit


class CommitmentOut(BaseModel):
    id: UUID
    title: str
    starts_at: datetime
    ends_at: datetime
    repeats: Repeat | None
    timezone: str = Field(description="The clock its weeks, last_day and skipped_days are read on")
    last_day: date | None
    skipped_days: list[date] = Field(
        description="The days on which a weekly one would start, but was skipped"
    )
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def of(cls, commitment: Commitment) -> CommitmentOut:
        return cls(
            id=commitment.id,
            title=commitment.title,
            starts_at=commitment.span.start,
            ends_at=commitment.span.end,
            repeats=commitment.repeats,
            timezone=commitment.timezone,
            last_day=commitment.last_day,
            skipped_days=list(commitment.skipped_days),
            created_at=commitment.created_at,
            change_number=commitment.change_number,
            deleted_at=commitment.deleted_at,
        )


class OccurrenceOut(BaseModel):
    """One time a commitment happens."""

    commitment_id: UUID
    calendar_id: UUID | None = Field(
        description="The imported calendar it comes from; null for one you added yourself. "
        "An imported one can only be changed in its own calendar"
    )
    title: str
    starts_at: datetime
    ends_at: datetime

    @classmethod
    def of(cls, occurrence: Occurrence) -> OccurrenceOut:
        return cls(
            commitment_id=occurrence.commitment_id,
            calendar_id=occurrence.calendar_id,
            title=occurrence.title,
            starts_at=occurrence.span.start,
            ends_at=occurrence.span.end,
        )


class AllDayEventOut(BaseModel):
    id: UUID
    calendar_id: UUID
    title: str
    first_day: date
    last_day: date = Field(description="Its last day; the same as first_day if it lasts one day")

    @classmethod
    def of(cls, event: AllDayEvent) -> AllDayEventOut:
        return cls(
            id=event.id,
            calendar_id=event.calendar_id,
            title=event.title,
            first_day=event.first_day,
            last_day=event.last_day,
        )


class OtherDayBlockOut(BaseModel):
    block_id: UUID
    day: date = Field(description="The day whose plan it is in. Plan that day again to move it")
    title: str
    starts_at: datetime
    ends_at: datetime

    @classmethod
    def of(cls, block: OtherDayBlock) -> OtherDayBlockOut:
        return cls(
            block_id=block.id,
            day=block.day,
            title=block.title,
            starts_at=block.span.start,
            ends_at=block.span.end,
        )


class CommitmentClashOut(BaseModel):
    reason: Literal["commitment_clash"] = "commitment_clash"
    message: str
    block_id: UUID
    commitment_id: UUID

    @classmethod
    def of(cls, block: Block, commitment: Occurrence) -> CommitmentClashOut:
        return cls(
            message=f'"{block.title}" overlaps "{commitment.title}"',
            block_id=block.id,
            commitment_id=commitment.commitment_id,
        )


class BrokenRuleOut(BaseModel):
    reason: Literal["broken_rule"] = "broken_rule"
    message: str
    block_id: UUID

    @classmethod
    def of(cls, block: Block, problem: str) -> BrokenRuleOut:
        return cls(message=f'"{block.title}" {problem}', block_id=block.id)


class MissedBlockOut(BaseModel):
    reason: Literal["missed_block"] = "missed_block"
    message: str
    block_id: UUID

    @classmethod
    def of(cls, block: Block) -> MissedBlockOut:
        return cls(message=f'"{block.title}" didn\'t start', block_id=block.id)


class OverrunOut(BaseModel):
    reason: Literal["overrun"] = "overrun"
    message: str
    block_id: UUID
    overrun_block_id: UUID = Field(description="The block that it ran into")

    @classmethod
    def of(cls, overrun: Overrun) -> OverrunOut:
        return cls(
            message=f'"{overrun.block.title}" took {overrun.actual_minutes} minutes '
            f'and ran into "{overrun.into.title}"',
            block_id=overrun.block.id,
            overrun_block_id=overrun.into.id,
        )


type OutOfDateReason = Annotated[
    CommitmentClashOut | BrokenRuleOut | MissedBlockOut | OverrunOut, Field(discriminator="reason")
]


class DayPlanOut(BaseModel):
    day: date
    timezone: str = Field(description="The owner's time zone, which decides when the day starts")
    version: int = Field(
        description="Goes up by one each time the day is planned again, loses a closed task's "
        "blocks, or a check-in changes whether the plan holds"
    )
    reason: PlanReason | None
    change_number: int | None
    blocks: list[BlockOut]
    out_of_date: bool = Field(
        description="Whether the plan no longer holds. Nothing moves until a new plan is submitted"
    )
    out_of_date_reasons: list[OutOfDateReason] = Field(
        description="Each block, not over yet, that a commitment overlaps; each block, not "
        "started or pinned, that breaks a rule you changed since; and each check-in "
        "since the day was last planned that says a block didn't start or ran into another. "
        f"At most {MAX_CLASHES} overlaps are given"
    )
    commitments: list[OccurrenceOut] = Field(
        description="What is fixed this day. Blocks must not overlap these"
    )
    all_day_events: list[AllDayEventOut] = Field(
        description="Whole-day events from imported calendars. They block no time"
    )
    events_left_out: int = Field(
        description=f"How many more events are in the day. At most {MAX_IN_DAY} commitments and "
        f"{MAX_IN_DAY} all-day events are given, and your own commitments come first. Blocks must "
        "not overlap the commitments left out either"
    )
    reminders: list[ReminderOut] = Field(
        description="Quick reminders due this day. They take no time, so blocks may cover them"
    )
    blocks_of_other_days: list[OtherDayBlockOut] = Field(
        description="Blocks in another day's plan that a change of time zone brought into this "
        "day, or that end or start right next to it. This day's blocks must leave a break "
        "around these"
    )

    @classmethod
    def of(
        cls,
        day: date,
        timezone: str,
        plan: DayPlan | None,
        commitments: Sequence[Occurrence],
        all_day_events: Sequence[AllDayEvent],
        clashes: Sequence[tuple[Block, Occurrence]],
        broken_rules: Sequence[tuple[Block, str]],
        reminders: Sequence[Reminder],
        other_days: Sequence[OtherDayBlock],
    ) -> DayPlanOut:
        reasons: list[OutOfDateReason] = [CommitmentClashOut.of(*clash) for clash in clashes]
        reasons += [BrokenRuleOut.of(*broken) for broken in broken_rules]
        if plan:
            reasons += [MissedBlockOut.of(block) for block in plan.unsettled_misses()]
            reasons += [OverrunOut.of(overrun) for overrun in plan.unsettled_overruns()]
        given, given_all_day = first_of_day(commitments), all_day_events[:MAX_IN_DAY]
        return cls(
            day=day,
            timezone=timezone,
            version=plan.version if plan else 0,
            reason=plan.reason if plan else None,
            change_number=plan.change_number if plan else None,
            blocks=[BlockOut.of(block) for block in plan.blocks] if plan else [],
            out_of_date=bool(reasons),
            out_of_date_reasons=reasons,
            commitments=[OccurrenceOut.of(commitment) for commitment in given],
            all_day_events=[AllDayEventOut.of(event) for event in given_all_day],
            events_left_out=len(commitments)
            - len(given)
            + len(all_day_events)
            - len(given_all_day),
            reminders=[ReminderOut.of(reminder) for reminder in reminders],
            blocks_of_other_days=[OtherDayBlockOut.of(block) for block in other_days],
        )


class PlanningRulesOut(BaseModel):
    """What a submitted plan must keep to on this day."""

    hours_start: datetime | None = Field(
        description="No block starts before this; null if nothing is planned on this weekday"
    )
    hours_end: datetime | None = Field(description="No block ends after this")
    break_minutes: int = Field(description="The shortest gap between two blocks")
    min_block_minutes: int = Field(
        description="The shortest block, unless the task has less time than this left to plan"
    )
    max_block_minutes: int

    @classmethod
    def of(cls, day_rules: DayRules) -> PlanningRulesOut:
        hours, rules = day_rules.hours, day_rules.limits
        return cls(
            hours_start=hours and hours.start,
            hours_end=hours and hours.end,
            break_minutes=rules.break_minutes,
            min_block_minutes=rules.min_block_minutes,
            max_block_minutes=rules.max_block_minutes,
        )


class PlanningInputsOut(BaseModel):
    """Everything needed to plan one day."""

    current: DayPlanOut
    planned_tasks: list[TaskOut] = Field(
        description="The tasks of the blocks in `current`, except deleted ones"
    )
    waiting_tasks: list[TaskOut] = Field(
        description="Tasks with time in no day plan yet. One with no duration can't be planned, "
        "so it is only in /attention"
    )
    rules: PlanningRulesOut


def _storable_secret(value: SecretStr) -> SecretStr:
    _storable(value.get_secret_value())
    return value


CalendarName = Annotated[Storable, Field(min_length=1, max_length=200)]


class CalendarLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: UUID | None = Field(default=None, description="Send your own id to make retries safe")
    name: CalendarName
    link: Annotated[SecretStr, Field(max_length=2000), AfterValidator(_storable_secret)] = Field(
        description="An https:// or webcal:// address of a calendar. It is never shown again"
    )


class UnreadableEventOut(BaseModel):
    title: str
    reason: str


class CalendarOut(BaseModel):
    """An imported calendar. Its link is left out, because it works like a password."""

    id: UUID
    name: str
    source: CalendarSource
    checked_at: datetime = Field(description="When it was last read or tried; about every hour")
    read_at: datetime = Field(description="When it was last read successfully")
    read_until: date = Field(
        description="The last day its events are known for. It moves along as time passes"
    )
    failure: str | None = Field(
        description="Why the last try failed; null if it worked. Events stay as they were"
    )
    unreadable_events: list[UnreadableEventOut] = Field(
        description="Events that couldn't be understood. If one could before, it stays as it was"
    )
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def of(cls, calendar: Calendar) -> CalendarOut:
        return cls(
            id=calendar.id,
            name=calendar.name,
            source=calendar.source,
            checked_at=calendar.checked_at,
            read_at=calendar.read_at,
            read_until=calendar.read_until,
            failure=calendar.failure,
            unreadable_events=[
                UnreadableEventOut(title=event.title, reason=event.reason)
                for event in calendar.unreadable
            ],
            created_at=calendar.created_at,
            change_number=calendar.change_number,
            deleted_at=calendar.deleted_at,
        )


def _known_timezone(name: str) -> str:
    if not is_timezone(name):
        raise ValueError(f"unknown time zone {name!r}; use an IANA name such as Europe/London")
    return name


class HoursIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: Annotated[time, AfterValidator(_clock_time)]
    end: Annotated[time, AfterValidator(_clock_time)]

    @model_validator(mode="after")
    def _ends_later(self) -> Self:
        if self.end <= self.start:
            raise ValueError("end must be after start, on the same day")
        return self


class SettingsEditIn(BaseModel):
    """What to change about the settings. A field you leave out stays as it is."""

    model_config = ConfigDict(extra="forbid")

    timezone: Annotated[str, AfterValidator(_known_timezone)] | None = Field(
        default=None,
        description="The one time zone everything is shown in, as an IANA name such as "
        "Europe/London. It only changes when you change it here",
    )
    planning_hours: dict[Weekday, HoursIn | None] | None = Field(
        default=None,
        description="When blocks may be planned, on your clock. Weekdays you leave out stay as "
        "they are, and null plans nothing on that weekday",
    )
    break_minutes: int | None = Field(
        default=None, ge=0, le=1440, description="The shortest gap between two blocks"
    )
    min_block_minutes: int | None = Field(default=None, ge=1, le=1440)
    max_block_minutes: int | None = Field(default=None, ge=1, le=1440)

    @model_validator(mode="after")
    def _changes_something(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("send at least one field to change")
        for name in sorted(self.model_fields_set):
            if getattr(self, name) is None:
                raise ValueError(f"{name} can't be null")
        return self

    def weekday_hours(self) -> dict[Weekday, Hours | None]:
        return {
            weekday: None if hours is None else Hours(hours.start, hours.end)
            for weekday, hours in (self.planning_hours or {}).items()
        }

    def rules(self) -> RulesEdit:
        edit: RulesEdit = {}
        if self.break_minutes is not None:
            edit["break_minutes"] = self.break_minutes
        if self.min_block_minutes is not None:
            edit["min_block_minutes"] = self.min_block_minutes
        if self.max_block_minutes is not None:
            edit["max_block_minutes"] = self.max_block_minutes
        return edit


class HoursOut(BaseModel):
    start: time
    end: time


class SettingsOut(BaseModel):
    timezone: str = Field(description="The one time zone to show everything in")
    planning_hours: dict[Weekday, HoursOut | None] = Field(
        description="On your clock; null when nothing is planned on that weekday"
    )
    break_minutes: int
    min_block_minutes: int
    max_block_minutes: int
    change_number: int | None = Field(description="Null while these are the starting values")

    @classmethod
    def of(cls, settings: PlannerSettings) -> SettingsOut:
        rules = settings.rules
        return cls(
            timezone=settings.timezone,
            planning_hours={
                weekday: hours and HoursOut(start=hours.start, end=hours.end)
                for weekday, hours in rules.hours.items()
            },
            break_minutes=rules.break_minutes,
            min_block_minutes=rules.min_block_minutes,
            max_block_minutes=rules.max_block_minutes,
            change_number=settings.change_number,
        )


class JournalSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    always_ask: bool = Field(
        description="True to have every action found in an entry wait for your answer"
    )


class JournalSettingsOut(BaseModel):
    always_ask: bool
    change_number: int | None = Field(description="Null while these are the starting values")

    @classmethod
    def of(cls, settings: JournalSettings) -> JournalSettingsOut:
        return cls(always_ask=settings.always_ask, change_number=settings.change_number)


class AccountOut(BaseModel):
    id: str
    email: str
    name: str | None = Field(description="As Google gives it. Null until the first sign-in")


class SignInOut(BaseModel):
    id: UUID
    browser: str | None = Field(description="What it says it is, in its own words")
    signed_in_at: datetime
    last_used_at: datetime = Field(description="To within a minute")
    current: bool = Field(description="True for the browser that is asking")

    @classmethod
    def of(cls, sign_in: SignIn, *, current: bool) -> SignInOut:
        return cls(
            id=sign_in.id,
            browser=sign_in.browser,
            signed_in_at=sign_in.signed_in_at,
            last_used_at=sign_in.last_used_at,
            current=current,
        )
