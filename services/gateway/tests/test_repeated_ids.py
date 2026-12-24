import uuid
from typing import Any

import httpx
import pytest

DUE = "2027-01-11T09:00:00Z"


@pytest.mark.parametrize(
    ("address", "body", "changed"),
    [
        ("/reminders", {"title": "Scales", "due_at": DUE}, {"title": "Arpeggios"}),
        ("/entries", {"text": "Scales"}, {"text": "Arpeggios"}),
        ("/categories", {"name": "Scales"}, {"name": "Arpeggios"}),
        ("/tasks", {"title": "Scales"}, {"title": "Arpeggios"}),
        (
            "/repeating-tasks",
            {"title": "Scales", "repeats": "daily", "first_day": "2027-01-09"},
            {"title": "Arpeggios"},
        ),
        (
            "/commitments",
            {"title": "Lesson", "starts_at": DUE, "ends_at": "2027-01-11T10:00:00Z"},
            {"title": "Exam"},
        ),
    ],
)
async def test_an_id_sent_again_with_something_else_is_refused_in_the_same_words(
    client: httpx.AsyncClient, address: str, body: dict[str, Any], changed: dict[str, Any]
) -> None:
    """The web app knows by these words that its first try was saved (web/src/shared/api)."""
    new_id = str(uuid.uuid4())
    headers = {"Idempotency-Key": new_id} if address == "/reminders" else {}
    own_id = {} if address == "/reminders" else {"id": new_id}

    first = await client.post(address, json=body | own_id, headers=headers)
    assert first.status_code == 201, first.text
    second = await client.post(address, json=body | own_id | changed, headers=headers)
    assert second.status_code == 409
    assert "was already used for a different" in second.json()["detail"]
