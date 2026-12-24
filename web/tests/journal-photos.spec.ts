import type { APIRequestContext, Page } from "@playwright/test";

import { CANT_REACH, cards, messages, written } from "./support/journal.ts";
import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const photos = (page: Page) =>
  page.getByRole("list", { name: "Photos", exact: true }).getByRole("listitem");
const chooser = (page: Page) => page.getByLabel("Add photos");
const heading = (page: Page) => page.getByRole("heading", { name: "Photos" });

/** A real picture. Not a screenshot, which adds a style that the app's rules refuse in Safari. */
async function picture(page: Page, name: string) {
  const address = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.getContext("2d")?.fillRect(0, 0, 300, 150);
    return canvas.toDataURL("image/jpeg");
  });
  const buffer = Buffer.from(address.replace(/^.*,/, ""), "base64");
  return { name, mimeType: "image/jpeg", buffer };
}

/**
 * Saves a photo that the page sends, but loses the answer. The photo is sent from here, because a
 * test can't read a file on its way out of Safari.
 */
async function loseAnswers(page: Page, request: APIRequestContext, photo: Buffer): Promise<void> {
  await page.route("**/images?*", async (route) => {
    const answer = await request.post(route.request().url(), { data: photo });
    expect(answer.ok()).toBe(true);
    await route.abort("connectionreset");
  });
}

/** The first bytes of an iPhone's own format, which are all that the API looks at. */
const heic = Buffer.from("\0\0\0\x18ftypheic\0\0\0\0mif1heic", "latin1");

async function saved(request: APIRequestContext, entryId: string): Promise<unknown[]> {
  const answer = await request.get(`/entries/${entryId}`);
  return ((await answer.json()) as { images: unknown[] }).images;
}

test("photos are added, opened and removed", async ({ page, request }) => {
  const id = await written(request, "The new piano");
  await page.goto(`/app/journal/${id}`);
  // An iPhone sends a JPEG because its own format isn't asked for, and this one comes first.
  await expect(chooser(page)).toHaveAttribute("accept", "image/jpeg,image/png,image/webp");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await chooser(page).setInputFiles([await picture(page, "a.jpg"), await picture(page, "b.jpg")]);
  await expect(photos(page)).toHaveCount(2);
  await expect(messages(page)).toContainText("Photo added");
  await expect(page.getByRole("list", { name: "Photos being added" })).toBeHidden();
  expect(await saved(request, id)).toHaveLength(2);
  const shown = photos(page).first().locator("button img");
  await shown.scrollIntoViewIfNeeded();
  await expect
    .poll(() => shown.evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBeGreaterThan(0);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await page.getByRole("button", { name: "Open Photo 1" }).click();
  const opened = page.getByRole("dialog", { name: "Photo 1" });
  await expect(opened.getByRole("img", { name: "Photo 1" })).toBeInViewport();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  const download = page.waitForEvent("download");
  await opened.getByRole("link", { name: "Download" }).click();
  expect((await download).suggestedFilename()).toBe("photo-1.jpeg");
  await opened.getByRole("button", { name: "Close" }).click();
  await expect(opened).toBeHidden();

  await page.getByRole("button", { name: "Open Photo 1" }).click();
  await opened.getByRole("button", { name: "Remove" }).click();
  const question = page.getByRole("dialog", { name: "Remove this photo?" });
  await question.getByRole("button", { name: "Keep it" }).click();
  await opened.getByRole("button", { name: "Remove" }).click();
  await question.getByRole("button", { name: "Remove" }).click();
  await expect(messages(page)).toContainText("Photo removed");
  await expect(photos(page)).toHaveCount(1);
  await expect(heading(page)).toBeFocused();
  expect(await saved(request, id)).toHaveLength(1);

  await page.getByRole("link", { name: "Back to the journal" }).click();
  await expect(cards(page)).toHaveText([/The new piano.*1 photo$/]);
});

test("trying again after a lost answer adds no second photo", async ({ page, request }) => {
  const id = await written(request, "The new piano");
  await page.goto(`/app/journal/${id}`);
  const photo = await picture(page, "piano.jpg");
  await loseAnswers(page, request, photo.buffer);
  await chooser(page).setInputFiles(photo);
  await expect(page.getByText("piano.jpg wasn’t added.")).toBeVisible();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  // It waits there, even after a look at another page.
  await page.getByRole("link", { name: "Back to the journal" }).click();
  await cards(page).getByRole("link").click();
  await expect(page.getByText("piano.jpg wasn’t added.")).toBeVisible();

  // The photo was saved. Once it is loaded it moves the button, also between press and release.
  await expect(photos(page)).toHaveCount(1);

  await page.unroute("**/images?*");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(messages(page)).toContainText("Photo added");
  await expect(page.getByText("piano.jpg")).toBeHidden();
  await expect(photos(page)).toHaveCount(1);
  expect(await saved(request, id)).toHaveLength(1);
});

test("a file that can't be a photo says why, and can be left out", async ({ page, request }) => {
  const id = await written(request, "The new piano");
  await page.goto(`/app/journal/${id}`);
  await chooser(page).setInputFiles([
    { name: "notes.jpg", mimeType: "image/jpeg", buffer: Buffer.from("not a picture") },
    await picture(page, "piano.jpg"),
  ]);
  // One that fails doesn't hold up the next.
  await expect(photos(page)).toHaveCount(1);
  await expect(page.getByText("The file is not a JPEG, PNG, WebP or HEIC image.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toBeHidden();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await page.getByRole("button", { name: "Leave it out" }).click();
  await expect(page.getByText("notes.jpg")).toBeHidden();
  await expect(heading(page)).toBeFocused();
});

test("a photo that is too big says so", async ({ page, request }) => {
  const id = await written(request, "The new piano");
  await page.goto(`/app/journal/${id}`);
  const buffer = Buffer.alloc(21 * 1024 * 1024);
  buffer.set([0xff, 0xd8, 0xff]);
  await chooser(page).setInputFiles({ name: "huge.jpg", mimeType: "image/jpeg", buffer });
  await expect(page.getByText("The image is over 20 MB.")).toBeVisible();
});

test("a photo in the iPhone's own format can be downloaded where it can't be shown", async ({
  page,
  request,
}) => {
  const id = await written(request, "The new piano");
  const added = await request.post(`/entries/${id}/images`, { data: heic });
  expect(added.status()).toBe(201);
  await page.goto(`/app/journal/${id}`);
  await page.getByText("Add photos").scrollIntoViewIfNeeded();
  await expect(page.getByText("Photo 1 can’t be shown here.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toBeHidden();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download" }).click();
  expect((await download).suggestedFilename()).toBe("photo-1.heic");
});

test("a photo that didn't load can be tried again", async ({ page, request }) => {
  const id = await written(request, "The new piano");
  await page.goto(`/app/journal/${id}`);
  await page.route("**/images/*", (route) => route.abort());
  await chooser(page).setInputFiles(await picture(page, "piano.jpg"));
  await expect(page.getByText("Photo 1 can’t be shown here.")).toBeVisible();
  await page.unroute("**/images/*");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("button", { name: "Open Photo 1" })).toBeFocused();
});

test("a photo is added anew if the one of an earlier try was removed", async ({
  page,
  request,
}) => {
  const id = await written(request, "The new piano");
  await page.goto(`/app/journal/${id}`);
  const photo = await picture(page, "piano.jpg");
  await loseAnswers(page, request, photo.buffer);
  await chooser(page).setInputFiles(photo);
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await page.unroute("**/images?*");
  const [image] = (await saved(request, id)) as [{ id: string }];
  await request.delete(`/entries/${id}/images/${image.id}`);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(photos(page)).toHaveCount(1);
  expect(await saved(request, id)).toHaveLength(1);
});
