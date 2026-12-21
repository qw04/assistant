from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class Event(BaseModel):
    """Fields every event has. Subclasses pin `type` and `version` with Literals."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: UUID = Field(description="Same id for the same fact, so consumers can deduplicate")
    occurred_at: AwareDatetime
    trace_id: str = Field(min_length=1)
