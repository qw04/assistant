"""Adding images to an entry, viewing them and removing them, as a client does."""

import asyncio
from datetime import timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest

from gateway.settings import Settings

JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00 a photo"
PNG = b"\x89PNG\r\n\x1a\n a screenshot"
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8  a photo"
# As an iPhone writes it, and with the general brand first and HEIC only as compatible.
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic a photo"
HEIC_BY_COMPATIBLE_BRAND = b"\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00mif1heic a photo"

MEGABYTE = 1024 * 1024


async def write(client: httpx.AsyncClient, text: str = "Recital day") -> dict[str, Any]:
    response = await client.post("/entries", json={"text": text})
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def upload(
    client: httpx.AsyncClient, entry_id: str, content: bytes = JPEG, **params: Any
) -> dict[str, Any]:
    response = await client.post(f"/entries/{entry_id}/images", content=content, params=params)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def images_of(client: httpx.AsyncClient, entry_id: str) -> list[str]:
    entry = (await client.get(f"/entries/{entry_id}")).json()
    return [image["id"] for image in entry["images"]]


@pytest.mark.parametrize(
    ("content", "media_type"),
    [
        (JPEG, "image/jpeg"),
        (PNG, "image/png"),
        (WEBP, "image/webp"),
        (HEIC, "image/heic"),
        (HEIC_BY_COMPATIBLE_BRAND, "image/heic"),
    ],
)
async def test_an_uploaded_image_can_be_viewed(
    client: httpx.AsyncClient, content: bytes, media_type: str
) -> None:
    entry = await write(client)
    added = await client.post(
        f"/entries/{entry['id']}/images",
        content=content,
        headers={"Content-Type": "text/html"},  # what the client claims doesn't matter
    )
    assert added.status_code == 201, added.text
    image = added.json()
    assert (image["media_type"], image["size_bytes"]) == (media_type, len(content))
    assert image["created_at"] == "2027-01-09T06:00:00Z"

    viewed = await client.get(added.headers["Location"])
    assert viewed.status_code == 200
    assert viewed.content == content
    assert viewed.headers["Content-Type"] == media_type
    assert viewed.headers["X-Content-Type-Options"] == "nosniff"
    assert viewed.headers["Cache-Control"] == "no-store"


async def test_an_entry_shows_its_images_in_the_order_they_were_added(
    client: httpx.AsyncClient, clock: Any
) -> None:
    entry, other = await write(client), await write(client, "Another day")
    assert entry["images"] == []
    added = []
    for content in (JPEG, PNG, WEBP):
        added.append(await upload(client, entry["id"], content))
        clock.now += timedelta(minutes=1)

    shown = (await client.get(f"/entries/{entry['id']}")).json()
    assert shown["images"] == added
    assert shown["change_number"] > entry["change_number"]
    assert shown["text_version"] == entry["text_version"]
    listed = {e["id"]: e["images"] for e in (await client.get("/entries")).json()}
    assert listed == {entry["id"]: added, other["id"]: []}


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"GIF89a a picture",
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"%PDF-1.7",
        b"RIFF\x10\x00\x00\x00WAVEfmt  a recording",
        b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00mp41isom a video",
        b"\x00\x00\x00\x18ftypavif\x00\x00\x00\x00mif1avif a picture",
        b"\x00\x00\x00\x10ftypisom\x00\x00\x00\x00heic after its list of brands",
        b"\x00\x00\x00\x00ftyp",
        b"\xff\xff\xff\xffftypisom" + b"\x00" * 1000 + b"heic",
        b"\xff\xd8",
    ],
)
async def test_anything_that_isnt_an_accepted_image_is_refused(
    client: httpx.AsyncClient, content: bytes
) -> None:
    entry = await write(client)
    refused = await client.post(
        f"/entries/{entry['id']}/images", content=content, headers={"Content-Type": "image/jpeg"}
    )
    assert refused.status_code == 415
    assert refused.json()["detail"] == "the file is not a JPEG, PNG, WebP or HEIC image"
    assert await images_of(client, entry["id"]) == []


async def test_an_image_that_is_too_big_is_refused(client: httpx.AsyncClient) -> None:
    entry = await write(client)
    biggest = JPEG.ljust(20 * MEGABYTE, b"\x00")
    path = f"/entries/{entry['id']}/images"
    refused = await client.post(path, content=biggest + b"\x00")
    assert refused.status_code == 413
    assert refused.json()["detail"] == "the image is over 20 MB"
    assert await images_of(client, entry["id"]) == []
    assert (await client.post(path, content=biggest)).status_code == 201


async def test_an_entry_can_have_twenty_images(client: httpx.AsyncClient) -> None:
    entry = await write(client)
    added = [await upload(client, entry["id"]) for _ in range(20)]
    path = f"/entries/{entry['id']}/images"
    refused = await client.post(path, content=JPEG)
    assert refused.status_code == 409
    assert refused.json()["detail"] == "an entry can have at most 20 images"

    # A retry adds nothing, and removing one makes room.
    retried = await client.post(path, content=JPEG, params={"id": added[0]["id"]})
    assert retried.status_code == 200
    await client.delete(f"{path}/{added[0]['id']}")
    assert (await client.post(path, content=JPEG)).status_code == 201


async def test_uploads_at_the_same_time_dont_go_over_the_limit(client: httpx.AsyncClient) -> None:
    entry = await write(client)
    for _ in range(18):
        await upload(client, entry["id"])
    path = f"/entries/{entry['id']}/images"
    answers = await asyncio.gather(*(client.post(path, content=JPEG) for _ in range(4)))
    assert sorted(answer.status_code for answer in answers) == [201, 201, 409, 409]
    assert len(await images_of(client, entry["id"])) == 20


async def test_retrying_an_upload_adds_nothing(client: httpx.AsyncClient) -> None:
    entry = await write(client)
    image_id = str(uuid4())
    added = await upload(client, entry["id"], id=image_id)
    assert added["id"] == image_id
    before = (await client.get(f"/entries/{entry['id']}")).json()

    path = f"/entries/{entry['id']}/images"
    retried = await client.post(path, content=JPEG, params={"id": image_id})
    assert (retried.status_code, retried.json()) == (200, added)
    assert (await client.get(f"/entries/{entry['id']}")).json() == before


async def test_an_id_used_for_a_different_image_is_refused(client: httpx.AsyncClient) -> None:
    entry, other = await write(client), await write(client)
    image = await upload(client, entry["id"])
    for entry_id, content in ((entry["id"], PNG), (other["id"], JPEG)):
        refused = await client.post(
            f"/entries/{entry_id}/images", content=content, params={"id": image["id"]}
        )
        assert refused.status_code == 409
        assert refused.json()["detail"] == "id was already used for a different image"
    viewed = await client.get(f"/entries/{entry['id']}/images/{image['id']}")
    assert viewed.content == JPEG


async def test_a_removed_image_is_gone_and_a_late_retry_doesnt_bring_it_back(
    client: httpx.AsyncClient, clock: Any
) -> None:
    entry = await write(client)
    image, kept = await upload(client, entry["id"]), await upload(client, entry["id"], PNG)
    before = (await client.get(f"/entries/{entry['id']}")).json()
    path = f"/entries/{entry['id']}/images/{image['id']}"

    removed = await client.delete(path)
    assert removed.status_code == 200
    assert removed.json() == image | {"deleted_at": "2027-01-09T06:00:00Z"}
    assert (await client.get(path)).status_code == 404
    after = (await client.get(f"/entries/{entry['id']}")).json()
    assert after["images"] == [kept]
    assert after["change_number"] > before["change_number"]

    clock.now += timedelta(hours=1)
    assert (await client.delete(path)).json() == removed.json()
    retried = await client.post(
        f"/entries/{entry['id']}/images", content=JPEG, params={"id": image["id"]}
    )
    assert (retried.status_code, retried.json()) == (200, removed.json())
    assert (await client.get(path)).status_code == 404


async def test_deleting_an_entry_stops_its_images_being_served(client: httpx.AsyncClient) -> None:
    entry = await write(client)
    image = await upload(client, entry["id"])
    path = f"/entries/{entry['id']}/images"

    deleted = await client.delete(f"/entries/{entry['id']}")
    assert deleted.json()["images"] == []
    assert (await client.get(f"{path}/{image['id']}")).status_code == 404
    refused = await client.post(path, content=JPEG)
    assert (refused.status_code, refused.json()["detail"]) == (409, "the entry is deleted")
    # It can still be removed for good.
    assert (await client.delete(f"{path}/{image['id']}")).status_code == 200


async def test_an_image_in_a_quick_tasks_entry_shows_it_in_the_journal(
    client: httpx.AsyncClient,
) -> None:
    task = (await client.post("/tasks", json={"title": "Learn this piece"})).json()
    await upload(client, task["entry_id"])
    [listed] = (await client.get("/entries")).json()
    assert (listed["id"], listed["kind"]) == (task["entry_id"], "written")


async def test_unknown_entries_and_images_are_not_found(client: httpx.AsyncClient) -> None:
    entry, other = await write(client), await write(client)
    image = await upload(client, entry["id"])
    assert (await client.post(f"/entries/{uuid4()}/images", content=JPEG)).status_code == 404
    for entry_id, image_id in (
        (entry["id"], uuid4()),
        (uuid4(), image["id"]),
        (other["id"], image["id"]),
    ):
        path = f"/entries/{entry_id}/images/{image_id}"
        assert (await client.get(path)).status_code == 404
        assert (await client.delete(path)).status_code == 404
    assert await images_of(client, entry["id"]) == [image["id"]]


async def test_an_image_whose_file_was_lost_is_not_found_until_it_is_uploaded_again(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    entry = await write(client)
    image = await upload(client, entry["id"])
    for file in settings.images_folder.iterdir():
        file.unlink()
    viewed = await client.get(f"/entries/{entry['id']}/images/{image['id']}")
    assert (viewed.status_code, viewed.json()["detail"]) == (404, "the image's file is missing")

    path = f"/entries/{entry['id']}/images"
    again = await client.post(path, content=JPEG, params={"id": image["id"]})
    assert (again.status_code, again.json()) == (200, image)
    assert (await client.get(f"{path}/{image['id']}")).content == JPEG


async def test_images_need_the_token(anon: httpx.AsyncClient) -> None:
    path = f"/entries/{uuid4()}/images"
    assert (await anon.post(path, content=JPEG)).status_code == 401
    assert (await anon.get(f"{path}/{uuid4()}")).status_code == 401
    assert (await anon.delete(f"{path}/{uuid4()}")).status_code == 401
