from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from assistant_journal.categories import (
    CategoryDeletedError,
    CategoryIdConflictError,
    CategoryNameTakenError,
    CategoryNotFoundError,
    CategoryStore,
    NewCategory,
)
from gateway.auth import Owner
from gateway.schemas import CategoryIn, CategoryOut, CategoryRenameIn, ListedCategoryOut

router = APIRouter(prefix="/categories", tags=["journal"])


def _categories(request: Request) -> CategoryStore:
    store: CategoryStore = request.app.state.categories
    return store


Categories = Annotated[CategoryStore, Depends(_categories)]
_TAKEN: dict[int | str, dict[str, Any]] = {
    409: {"description": "You already have a category with that name, or this one is deleted"}
}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": CategoryOut, "description": "Repeat of an earlier create with the same id"},
        **_TAKEN,
    },
)
async def create_category(
    body: CategoryIn, owner: Owner, categories: Categories, request: Request, response: Response
) -> CategoryOut:
    new = NewCategory(id=body.id or uuid4(), name=body.name)
    with _category_errors():
        category, created = await categories.add(owner, new, _now(request))
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/categories/{category.id}"
    return CategoryOut.of(category)


@router.get("")
async def list_categories(owner: Owner, categories: Categories) -> list[ListedCategoryOut]:
    """Your categories, by name."""
    counts = await categories.count_entries(owner)
    return [
        ListedCategoryOut(
            **CategoryOut.of(category).model_dump(), entry_count=counts.get(category.id, 0)
        )
        for category in await categories.list(owner)
    ]


@router.get("/{category_id}")
async def get_category(category_id: UUID, owner: Owner, categories: Categories) -> CategoryOut:
    with _category_errors():
        return CategoryOut.of(await categories.get(owner, category_id))


@router.patch("/{category_id}", responses=_TAKEN)
async def rename_category(
    category_id: UUID,
    body: CategoryRenameIn,
    owner: Owner,
    categories: Categories,
    request: Request,
) -> CategoryOut:
    """Rename a category. Its entries stay in it."""
    with _category_errors():
        return CategoryOut.of(await categories.rename(owner, category_id, body.name, _now(request)))


@router.delete("/{category_id}")
async def delete_category(
    category_id: UUID, owner: Owner, categories: Categories, request: Request
) -> CategoryOut:
    """Delete a category. Its entries stay in the journal, and its name can be used again."""
    with _category_errors():
        return CategoryOut.of(await categories.delete(owner, category_id, _now(request)))


@contextmanager
def _category_errors() -> Iterator[None]:
    try:
        yield
    except CategoryNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "category not found") from None
    except CategoryDeletedError:
        raise HTTPException(status.HTTP_409_CONFLICT, "the category is deleted") from None
    except CategoryNameTakenError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    except CategoryIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different category"
        ) from None


def _now(request: Request) -> datetime:
    clock: Callable[[], datetime] = request.app.state.planner_clock
    return clock()
