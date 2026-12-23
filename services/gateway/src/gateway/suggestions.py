from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from assistant_journal.lifecycle import InvalidSuggestionStepError
from assistant_journal.suggestions import CategorySuggestionStore, SuggestionNotFoundError
from gateway.auth import Owner
from gateway.journal import entry_errors
from gateway.schemas import CategorySuggestionOut

router = APIRouter(prefix="/category-suggestions", tags=["journal"])


def _suggestions(request: Request) -> CategorySuggestionStore:
    store: CategorySuggestionStore = request.app.state.suggestions
    return store


Suggestions = Annotated[CategorySuggestionStore, Depends(_suggestions)]
_ANSWERED: dict[int | str, dict[str, Any]] = {
    409: {"description": "You answered it differently, or it was replaced"}
}
_NOT_ACCEPTABLE: dict[int | str, dict[str, Any]] = {
    409: {"description": "You dismissed it, it was replaced, or its entry is deleted"}
}


@router.get("")
async def list_category_suggestions(
    owner: Owner, suggestions: Suggestions
) -> list[CategorySuggestionOut]:
    """The new categories that wait for your answer, oldest first."""
    return [CategorySuggestionOut.of(s) for s in await suggestions.waiting(owner)]


@router.post("/{suggestion_id}/accept", responses=_NOT_ACCEPTABLE)
async def accept_category_suggestion(
    suggestion_id: UUID, owner: Owner, suggestions: Suggestions, request: Request
) -> CategorySuggestionOut:
    """Add the category to your list and put the entry in it.

    If you have one with that name by now, the entry goes in that one.
    """
    clock: Callable[[], datetime] = request.app.state.planner_clock
    with _suggestion_errors(), entry_errors():
        return CategorySuggestionOut.of(await suggestions.accept(owner, suggestion_id, clock()))


@router.post("/{suggestion_id}/dismiss", responses=_ANSWERED)
async def dismiss_category_suggestion(
    suggestion_id: UUID, owner: Owner, suggestions: Suggestions
) -> CategorySuggestionOut:
    """Turn it down. Reading the same entry again won't suggest it again."""
    with _suggestion_errors():
        return CategorySuggestionOut.of(await suggestions.dismiss(owner, suggestion_id))


@contextmanager
def _suggestion_errors() -> Iterator[None]:
    try:
        yield
    except SuggestionNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "suggestion not found") from None
    except InvalidSuggestionStepError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
