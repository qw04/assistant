import type { APIRequestContext, Page } from "@playwright/test";

import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const CANT_REACH = "The assistant can't be reached. Check your connection, then try again.";

const cards = (page: Page) => page.getByRole("main").getByRole("listitem");
const text = (page: Page) => page.getByLabel("Text");
const save = (page: Page) => page.getByRole("button", { name: "Save entry" });
const messages = (page: Page) => page.getByRole("status", { name: "Messages" });
const heading = (page: Page) => page.getByRole("heading", { level: 1 });

/** Adds an entry as if it were written at `at`. */
async function written(request: APIRequestContext, entry: string, at?: string): Promise<string> {
  if (at !== undefined) await request.post("/test/clock", { data: { now: at } });
  const answer = await request.post("/entries", { data: { text: entry } });
  expect(answer.status()).toBe(201);
  return ((await answer.json()) as { id: string }).id;
}

async function savedTexts(request: APIRequestContext): Promise<string[]> {
  const answer = await request.get("/entries?include_quick=true");
  return ((await answer.json()) as { text: string }[]).map((entry) => entry.text);
}

/** Lets the API do what is asked but loses its answers, until the returned function is called. */
async function loseAnswers(page: Page): Promise<() => Promise<void>> {
  await page.route("**/entries", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    await route.fetch();
    await route.abort("connectionreset");
  });
  return () => page.unroute("**/entries");
}

/** Holds back every change to entries until the returned function is called. */
async function holdChanges(page: Page): Promise<() => void> {
  const held = Promise.withResolvers<undefined>();
  await page.route("**/entries{,/*}", async (route) => {
    if (route.request().method() !== "GET") await held.promise;
    await route.continue();
  });
  return () => {
    held.resolve(undefined);
  };
}

test.beforeEach(async ({ request }) => {
  await request.patch("/settings", { data: { timezone: "Asia/Kolkata" } });
});

test("an entry is written, opened, edited and deleted", async ({ page, request }) => {
  await page.goto("/app/journal");
  await expect(page.getByText("Nothing written yet.")).toBeVisible();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await page.getByRole("link", { name: "Write an entry" }).click();
  await expect(heading(page)).toBeFocused();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await text(page).fill("Practise scales\n\nThen the left hand alone");
  await save(page).click();
  await expect(messages(page)).toContainText("Entry saved");
  await expect(page).toHaveURL("/app/journal");
  await cards(page).getByRole("link", { name: "Practise scales" }).click();

  await expect(heading(page)).toHaveText("Entry");
  await expect(page.getByText("Then the left hand alone")).toBeVisible();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await page.getByRole("link", { name: "Edit" }).click();
  await expect(text(page)).toHaveValue("Practise scales\n\nThen the left hand alone");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await text(page).fill("Practise arpeggios");
  await save(page).click();
  await expect(heading(page)).toHaveText("Entry");
  await expect(page.getByText("Practise arpeggios")).toBeVisible();

  await page.getByRole("button", { name: "Delete" }).click();
  const question = page.getByRole("dialog", { name: "Delete this entry?" });
  await expect(question).toContainText("Its tasks and reminders stay.");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await question.getByRole("button", { name: "Keep it" }).click();
  expect(await savedTexts(request)).toEqual(["Practise arpeggios"]);

  await page.getByRole("button", { name: "Delete" }).click();
  await question.getByRole("button", { name: "Delete" }).click();
  await expect(messages(page)).toContainText("Entry deleted");
  await expect(page.getByText("Nothing written yet.")).toBeVisible();
  expect(await savedTexts(request)).toEqual([]);
});

test("entries are grouped by the owner's days, newest first", async ({ page, request }) => {
  // 18:30 UTC is midnight in India, where the owner is.
  await written(request, "Before midnight", "2027-07-08T18:29:00Z");
  await written(request, "After midnight", "2027-07-08T18:31:00Z");
  await written(request, "In the morning", "2027-07-09T03:30:00Z");
  await page.goto("/app/journal");

  const friday = page.getByRole("region", { name: "Fri 9 Jul 2027" });
  await expect(friday.getByRole("listitem")).toHaveText([
    "In the morning09:00",
    "After midnight00:01",
  ]);
  const thursday = page.getByRole("region", { name: "Thu 8 Jul 2027" });
  await expect(thursday.getByRole("listitem")).toHaveText(["Before midnight23:59"]);
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "Fri 9 Jul 2027",
    "Thu 8 Jul 2027",
  ]);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
});

test("a long entry is cut short in the list and opens in full", async ({ page, request }) => {
  const long = `${"🎹".repeat(400)} ${"scales ".repeat(100)}the end`;
  await written(request, long);
  await page.goto("/app/journal");
  await expect(cards(page)).toContainText(`${"🎹".repeat(200)}…`);
  await expect(cards(page)).not.toContainText("the end");
  expect((await cards(page).boundingBox())?.height).toBeLessThan(200);
  await expectNoSidewaysScroll(page);

  await cards(page).getByRole("link").click();
  await expect(page.getByText("the end")).toBeVisible();
  await expectNoSidewaysScroll(page);
});

test("older entries load on the way down, and the way back leads to the same place", async ({
  page,
  request,
}) => {
  for (let n = 1; n <= 70; n++) await written(request, `Entry ${n.toString()}.`);
  await page.goto("/app/journal");
  await expect(cards(page)).toHaveCount(30);

  await cards(page).last().scrollIntoViewIfNeeded();
  await expect(cards(page)).toHaveCount(60);
  await cards(page).last().scrollIntoViewIfNeeded();
  await expect(cards(page)).toHaveCount(70);
  await expect(cards(page).last()).toContainText("Entry 1.");
  await expect(page.getByRole("button", { name: "Load older entries" })).toBeHidden();

  const link = cards(page).getByRole("link", { name: "Entry 5." });
  await link.click();
  await expect(heading(page)).toHaveText("Entry");
  await expect(heading(page)).toBeInViewport();
  await page.goBack();
  await expect(link).toBeInViewport();
});

test("older entries that can't be loaded can be tried again", async ({ page, request }) => {
  for (let n = 1; n <= 31; n++) await written(request, `Entry ${n.toString()}.`);
  await page.route("**/entries?*before=*", (route) => route.abort());
  await page.goto("/app/journal");
  await cards(page).last().scrollIntoViewIfNeeded();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expect(cards(page)).toHaveCount(30);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await page.unroute("**/entries?*before=*");
  await page.getByRole("button", { name: "Load older entries" }).click();
  await expect(cards(page)).toHaveCount(31);
  await expect(page.getByText(CANT_REACH)).toBeHidden();
});

test("entries are browsed by days and progress together", async ({ page, request }) => {
  const reminder = { kind: "reminder", title: "Call", due_at: "2027-08-01T09:00:00Z" };
  const withAction = async (words: string, at: string) => {
    const id = await written(request, words, at);
    const added = await request.post(`/entries/${id}/actions`, {
      data: { sentence: words, details: reminder },
    });
    expect(added.status(), await added.text()).toBe(201);
  };
  await withAction("Call the tuner", "2027-07-08T06:00:00Z");
  await withAction("Call the school", "2027-07-09T06:00:00Z");
  await written(request, "A quiet day", "2027-07-09T07:00:00Z");

  await page.goto("/app/journal");
  await expect(cards(page)).toHaveCount(3);
  await page.getByRole("radio", { name: "Nothing to do" }).check();
  await expect(cards(page)).toHaveText([/A quiet day/]);
  await page.getByRole("radio", { name: "Still to do" }).check();
  await expect(cards(page)).toHaveText([/Call the school/, /Call the tuner/]);

  await page.getByText("Days and quick tasks").click();
  await page.getByLabel("From").fill("2027-07-09");
  await expect(cards(page)).toHaveText([/Call the school/]);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  // They are kept when an entry is opened, and when the page is loaded again.
  await cards(page).getByRole("link").click();
  await page.getByRole("link", { name: "Back to the journal" }).click();
  await page.reload();
  await expect(page.getByRole("radio", { name: "Still to do" })).toBeChecked();
  await expect(page.getByLabel("From")).toHaveValue("2027-07-09");
  await expect(cards(page)).toHaveText([/Call the school/]);

  // The two days can be given in either order.
  await page.getByLabel("To", { exact: true }).fill("2027-07-08");
  await expect(cards(page)).toHaveCount(2);

  await page.getByRole("radio", { name: "All done" }).check();
  await expect(page.getByText("No entries match.")).toBeVisible();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await page.getByRole("button", { name: "Show all entries" }).click();
  await expect(cards(page)).toHaveCount(3);
  await expect(page.getByLabel("From")).toHaveValue("");
});

test("a day can be typed one figure at a time", async ({ page, browserName }) => {
  test.skip(browserName === "webkit", "Safari's day field takes figures in its own way");
  await page.goto("/app/journal");
  await page.getByText("Days and quick tasks").click();
  await page.getByLabel("From").focus();
  await page.keyboard.type("08092027");
  await expect(page.getByLabel("From")).toHaveValue("2027-08-09");
  await expect(page).toHaveURL("/app/journal?from=2027-08-09");
});

test("the one-line entries of quick tasks show only when asked for", async ({ page, request }) => {
  expect((await request.post("/tasks", { data: { title: "Buy strings" } })).status()).toBe(201);
  await written(request, "Written by hand");
  await page.goto("/app/journal");
  await expect(cards(page)).toHaveText([/Written by hand/]);

  await page.getByText("Days and quick tasks").click();
  await page.getByLabel("Show quick tasks").check();
  await expect(cards(page)).toHaveText([/Written by hand/, /Buy strings.*Quick task/]);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await cards(page).getByRole("link", { name: "Buy strings" }).click();
  await expect(page.getByRole("article")).toContainText("Quick task");
});

test("text is kept when saving fails and when the page is loaded again", async ({
  page,
  request,
}) => {
  await page.route("**/entries", (route) => route.abort());
  await page.goto("/app/journal/write");
  await text(page).fill("Practise scales");
  await save(page).click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expect(text(page)).toHaveValue("Practise scales");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await page.reload();
  await expect(text(page)).toHaveValue("Practise scales");
  await page.unroute("**/entries");
  await save(page).click();
  await expect(cards(page)).toHaveText([/Practise scales/]);
  expect(await savedTexts(request)).toEqual(["Practise scales"]);

  // The next one starts empty, and is another one even if it says the same.
  await page.getByRole("link", { name: "Write an entry" }).click();
  await expect(text(page)).toHaveValue("");
  await text(page).fill("Practise scales");
  await save(page).click();
  await expect(cards(page)).toHaveCount(2);
});

test("trying again after a lost answer makes no second entry", async ({ page, request }) => {
  const stopLosing = await loseAnswers(page);
  await page.goto("/app/journal/write");
  await text(page).fill("Practise scales");
  await save(page).click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();

  // Not even in a page loaded anew.
  await page.reload();
  await stopLosing();
  await save(page).click();
  await expect(cards(page)).toHaveText([/Practise scales/]);
  expect(await savedTexts(request)).toEqual(["Practise scales"]);
});

test("other text written after a lost answer never replaces what was saved", async ({ page }) => {
  const stopLosing = await loseAnswers(page);
  await page.goto("/app/journal/write");
  await text(page).fill("Practise scales");
  await save(page).click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();

  await stopLosing();
  await text(page).fill("Call the tuner");
  await save(page).click();
  await expect(page.getByText("This was already saved, as it was before")).toBeVisible();
  await save(page).click();
  await expect(cards(page)).toHaveText([/Call the tuner/, /Practise scales/]);
});

test("text is saved anew if the entry of an earlier try was deleted", async ({ page, request }) => {
  const stopLosing = await loseAnswers(page);
  await page.goto("/app/journal/write");
  await text(page).fill("Practise scales");
  await save(page).click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await stopLosing();
  const [entry] = (await (await request.get("/entries")).json()) as [{ id: string }];
  await request.delete(`/entries/${entry.id}`);

  await save(page).click();
  await expect(cards(page)).toHaveText([/Practise scales/]);
});

test("a change to an entry is kept until it is saved or discarded", async ({ page, request }) => {
  const id = await written(request, "Practise scales");
  await page.goto(`/app/journal/${id}/edit`);
  await page.route(`**/entries/${id}`, (route) =>
    route.request().method() === "PATCH" ? route.abort() : route.fallback(),
  );
  await text(page).fill("Practise arpeggios");
  await save(page).click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await page.reload();
  await expect(text(page)).toHaveValue("Practise arpeggios");

  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await page.getByRole("button", { name: "Discard" }).click();
  const question = page.getByRole("dialog", { name: "Discard what you typed?" });
  await question.getByRole("button", { name: "Keep writing" }).click();
  await expect(text(page)).toHaveValue("Practise arpeggios");
  await page.getByRole("button", { name: "Discard" }).click();
  await question.getByRole("button", { name: "Discard" }).click();
  await expect(page.getByRole("article")).toContainText("Practise scales");
  await page.getByRole("link", { name: "Edit" }).click();
  await expect(text(page)).toHaveValue("Practise scales");
  await text(page).fill("Practise");
  await text(page).fill("Practise scales");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(heading(page)).toHaveText("Entry");
});

test("an entry takes no more text while it is saving", async ({ page, request }) => {
  const release = await holdChanges(page);
  await page.goto("/app/journal/write");
  await text(page).fill("Practise scales");
  await save(page).click();
  await expect(save(page)).toHaveAttribute("aria-disabled", "true");
  await text(page).press("End");
  await page.keyboard.type(" slowly");
  await expect(text(page)).toHaveValue("Practise scales");
  release();
  await expect(cards(page)).toHaveText([/Practise scales/]);
  expect(await savedTexts(request)).toEqual(["Practise scales"]);
});

test("text typed after coming back while an entry is saving is kept", async ({ page }) => {
  const release = await holdChanges(page);
  await page.goto("/app/journal/write");
  await text(page).fill("Practise scales");
  await save(page).click();
  await page.getByRole("link", { name: "Back to the journal" }).click();
  await page.getByRole("link", { name: "Write an entry" }).click();
  await text(page).fill("Call the tuner");
  release();
  await expect(messages(page)).toContainText("Entry saved");
  await expect(text(page)).toHaveValue("Call the tuner");
  await save(page).click();
  await expect(cards(page)).toHaveText([/Call the tuner/, /Practise scales/]);
});

test("saving doesn't pull the owner back from another page", async ({ page }) => {
  const release = await holdChanges(page);
  await page.goto("/app/journal/write");
  await text(page).fill("Practise scales");
  await save(page).click();
  await page.getByRole("link", { name: "Tasks" }).click();
  release();
  await expect(messages(page)).toContainText("Entry saved");
  await expect(heading(page)).toHaveText("Tasks");

  await page.goto("/app/journal/write");
  await expect(text(page)).toHaveValue("");
});

test("an entry that can't be deleted stays, and says why", async ({ page, request }) => {
  const id = await written(request, "Practise scales");
  await page.goto(`/app/journal/${id}`);
  await page.route(`**/entries/${id}`, (route) =>
    route.request().method() === "DELETE" ? route.abort() : route.fallback(),
  );
  await page.getByRole("button", { name: "Delete" }).click();
  const question = page.getByRole("dialog");
  await question.getByRole("button", { name: "Delete" }).click();
  await expect(question.getByText(CANT_REACH)).toBeVisible();
});

test("the question stays while the entry is being deleted", async ({ page, request }) => {
  const id = await written(request, "Practise scales");
  await page.goto(`/app/journal/${id}`);
  const release = await holdChanges(page);
  await page.getByRole("button", { name: "Delete" }).click();
  const question = page.getByRole("dialog");
  await question.getByRole("button", { name: "Delete" }).click();
  const keep = question.getByRole("button", { name: "Keep it" });
  await expect(keep).toHaveAttribute("aria-disabled", "true");
  await page.keyboard.press("Escape");
  await keep.click({ force: true });
  await expect(question).toBeVisible();
  release();
  await expect(messages(page)).toContainText("Entry deleted");
  await expect(heading(page)).toHaveText("Journal");
});

test("a deleted entry can be read but not changed", async ({ page, request }) => {
  const id = await written(request, "Practise scales");
  await request.delete(`/entries/${id}`);
  await page.goto(`/app/journal/${id}`);
  await expect(page.getByText("You deleted this entry.")).toBeVisible();
  await expect(page.getByText("Practise scales")).toBeVisible();
  await expect(page.getByRole("link", { name: "Edit" })).toBeHidden();
  await expect(page.getByRole("button", { name: "Delete" })).toBeHidden();

  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
});

test("a change typed to an entry that was deleted meanwhile can still be read", async ({
  page,
  request,
}) => {
  const id = await written(request, "Practise scales");
  await page.goto(`/app/journal/${id}/edit`);
  await text(page).fill("Practise arpeggios");
  await request.delete(`/entries/${id}`);
  await page.reload();
  await expect(page.getByText("This entry is deleted")).toBeVisible();
  await expect(page.getByText("Practise arpeggios")).toBeVisible();
  await expect(text(page)).toBeHidden();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
});

test("the address of no entry says that no page is there", async ({ page }) => {
  await page.goto(`/app/journal/${crypto.randomUUID()}`);
  await expect(heading(page)).toHaveText("Page not found");
});
