import type { Page } from "@playwright/test";

import { CANT_REACH, cards, category, messages, written } from "./support/journal.ts";
import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const picker = (page: Page) => page.getByRole("group", { name: "Categories" });
const row = (page: Page, name: string) => page.getByRole("listitem").filter({ hasText: name });

test("the categories are in view, and choosing one shows only its entries", async ({
  page,
  request,
}) => {
  const scales = await written(request, "Scales");
  const concert = await written(request, "Concert abroad");
  await written(request, "A quiet day");
  await category(request, "Piano", scales, concert);
  await category(request, "Travel", concert);
  await category(request, "Empty");
  await page.goto("/app/journal");

  await expect(picker(page)).toBeInViewport();
  await expect(picker(page).locator("label")).toHaveText([
    "All categories",
    /^Empty\s*0$/,
    /^Piano\s*2$/,
    /^Travel\s*1$/,
  ]);
  await expect(cards(page)).toHaveText([/quiet/, /Concert.*Piano, Travel/, /Scales.*Piano/]);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await picker(page).getByRole("radio", { name: "Piano" }).check();
  await expect(cards(page)).toHaveText([/Concert/, /Scales/]);
  await page.getByRole("radio", { name: "Still to do" }).check();
  await expect(page.getByText("No entries match.")).toBeVisible();
  await page.getByRole("radio", { name: "Nothing to do" }).check();

  // It is kept when an entry is opened, and when the page is loaded again.
  await cards(page).first().getByRole("link").click();
  await page.getByRole("link", { name: "Back to the journal" }).click();
  await expect(cards(page)).toHaveCount(2);
  await page.reload();
  await expect(picker(page).getByRole("radio", { name: "Piano" })).toBeChecked();
  await expect(cards(page)).toHaveCount(2);

  await picker(page).getByRole("radio", { name: "Empty" }).check();
  await page.getByRole("button", { name: "Show all entries" }).click();
  await expect(cards(page)).toHaveCount(3);
});

test("many categories don't widen the page, and the chosen one is in view", async ({
  page,
  request,
}) => {
  for (let n = 10; n < 30; n++) await category(request, `Category ${n.toString()}`);
  const last = await category(request, `Z${"z".repeat(49)}`);
  await page.goto(`/app/journal?category=${last}`);
  const chosen = picker(page).getByRole("radio", { name: "Zzz" });
  await expect(chosen).toBeChecked();
  await expect(chosen).toBeInViewport();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
});

test("entries are grouped by category, newest first in each", async ({ page, request }) => {
  const at = (minute: number) => `2027-07-09T03:${minute.toString().padStart(2, "0")}:00Z`;
  const ids: string[] = [];
  for (let n = 0; n < 12; n++) ids.push(await written(request, `Scales ${n.toString()}.`, at(n)));
  const trip = await written(request, "Concert abroad", at(30));
  await written(request, "A quiet day", at(31));
  await category(request, "Piano", ...ids, trip);
  await category(request, "Life");
  await category(request, "Travel", trip);

  await page.goto("/app/journal");
  await page.getByLabel("Order").selectOption("Grouped by category");
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "Life",
    "Piano",
    "Travel",
    "No category",
  ]);
  const group = (name: string) => page.getByRole("region", { name });
  await expect(group("Life")).toContainText("No entries.");
  await expect(group("Travel").getByRole("listitem")).toHaveText([/Concert abroad/]);
  await expect(group("No category").getByRole("listitem")).toHaveText([/quiet.*9 Jul 2027/]);
  await expect(group("Piano").getByRole("listitem")).toHaveCount(10);
  await expect(group("Piano").getByRole("listitem").first()).toContainText("Concert abroad");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await page.route("**/entries?*before=*", (route) => route.abort());
  await group("Piano").getByRole("button", { name: "More in Piano" }).click();
  await expect(group("Piano").getByText(CANT_REACH)).toBeVisible();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await page.unroute("**/entries?*before=*");
  await group("Piano").getByRole("button", { name: "More in Piano" }).click();
  await expect(group("Piano").getByRole("listitem")).toHaveCount(13);
  await expect(group("Piano").getByRole("listitem").last()).toContainText("Scales 0.");
  await expect(group("Piano").getByRole("button")).toBeHidden();
  await expect(group("Piano").getByRole("link", { name: "Scales 2." })).toBeFocused();

  await picker(page).getByRole("radio", { name: "Travel" }).check();
  await expect(page.getByRole("heading", { level: 2 })).toHaveText(["Travel"]);
});

test("categories are added, renamed and deleted", async ({ page, request }) => {
  await page.goto("/app/journal");
  await expect(page.getByText("None yet.")).toBeVisible();
  await page.getByRole("link", { name: "Add or change" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Categories");
  await expectAccessible(page);

  const name = page.getByLabel("New category");
  await name.fill("Piano");
  await page.getByRole("button", { name: "Add category" }).click();
  await expect(row(page, "Piano")).toContainText("No entries");
  await expect(name).toHaveValue("");
  await name.fill("PIANO");
  await page.getByRole("button", { name: "Add category" }).click();
  await expect(page.getByText("You already have a category called Piano.")).toBeVisible();
  await expect(name).toHaveValue("PIANO");
  await name.fill("Travel");
  await page.getByRole("button", { name: "Add category" }).click();
  await expect(row(page, "Travel")).toBeVisible();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await row(page, "Piano").getByRole("button", { name: "Rename" }).click();
  const renaming = page.getByRole("dialog", { name: "Rename “Piano”" });
  await expect(renaming.getByLabel("Name")).toHaveValue("Piano");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await renaming.getByLabel("Name").fill("Travel");
  await renaming.getByRole("button", { name: "Save name" }).click();
  await expect(renaming).toContainText("You already have a category called Travel.");
  await renaming.getByRole("button", { name: "Cancel" }).click();
  await row(page, "Piano").getByRole("button", { name: "Rename" }).click();
  await expect(renaming.getByLabel("Name")).toHaveValue("Piano");
  await renaming.getByLabel("Name").fill("Music");
  await renaming.getByRole("button", { name: "Save name" }).click();
  await expect(messages(page)).toContainText("Category renamed");
  await expect(row(page, "Music")).toBeVisible();

  const [music] = (await (await request.get("/categories")).json()) as [{ id: string }];
  for (const text of ["Scales", "Arpeggios"]) {
    const id = await written(request, text);
    await request.put(`/entries/${id}/categories`, { data: { category_ids: [music.id] } });
    await page.getByRole("link", { name: "Back to the journal" }).click();
    await page.getByRole("link", { name: "Add or change" }).click();
    // Before that, the journal's cards name the category too.
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Categories");
    await expect(row(page, "Music")).toContainText(text === "Scales" ? "1 entry" : "2 entries");
  }
  await row(page, "Music").getByRole("button", { name: "Delete" }).click();
  const question = page.getByRole("dialog", { name: "Delete “Music”?" });
  await expect(question).toContainText("Its entries stay in your journal.");
  await question.getByRole("button", { name: "Delete" }).click();
  await expect(messages(page)).toContainText("Category deleted");
  await expect(row(page, "Music")).toBeHidden();
  await expect(page.getByRole("heading", { name: "Your categories" })).toBeFocused();
  await page.getByRole("link", { name: "Back to the journal" }).click();
  await expect(cards(page)).toHaveCount(2);
  await expect(picker(page).locator("label")).toHaveText(["All categories", /Travel/]);
});

test("an address from before a category was deleted shows everything", async ({
  page,
  request,
}) => {
  const id = await category(request, "Piano", await written(request, "Scales"));
  await written(request, "A quiet day");
  await request.delete(`/categories/${id}`);
  await category(request, "Travel");
  await page.goto(`/app/journal?category=${id}`);
  await expect(cards(page)).toHaveCount(2);
  await expect(picker(page).getByRole("radio", { name: "All categories" })).toBeChecked();
});

test("adding a category again after a lost answer makes no second one", async ({
  page,
  request,
}) => {
  await page.goto("/app/journal/categories");
  await page.route("**/categories", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    await route.fetch();
    await route.abort("connectionreset");
  });
  await page.getByLabel("New category").fill("Piano");
  await page.getByRole("button", { name: "Add category" }).click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await page.unroute("**/categories");
  await page.getByRole("button", { name: "Add category" }).click();
  await expect(messages(page)).toContainText("Category added");
  await expect(row(page, "Piano")).toHaveCount(1);
  expect(await (await request.get("/categories")).json()).toHaveLength(1);
});

test("an entry is put in several categories, and in a new one", async ({ page, request }) => {
  const id = await written(request, "Concert abroad");
  await category(request, "Piano");
  await category(request, "Travel");
  const filed = async () => {
    const entry = (await (await request.get(`/entries/${id}`)).json()) as {
      categories: { name: string }[];
    };
    return entry.categories.map(({ name }) => name);
  };
  await page.goto(`/app/journal/${id}`);
  const choice = (name: string) => picker(page).getByRole("checkbox", { name });

  // Both count, however quickly they are chosen.
  await page.route(`**/entries/${id}/categories`, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 200));
    await route.continue();
  });
  await choice("Piano").check();
  await choice("Travel").check();
  await expect.poll(filed).toEqual(["Piano", "Travel"]);
  await expect(choice("Piano")).toBeChecked();
  await page.unroute(`**/entries/${id}/categories`);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await page.getByText("New category").click();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await page.getByLabel("Name").fill("Music");
  await page.getByRole("button", { name: "Add category" }).click();
  await expect(choice("Music")).toBeChecked();
  await choice("Piano").uncheck();
  await expect.poll(filed).toEqual(["Music", "Travel"]);

  await page.route(`**/entries/${id}/categories`, (route) => route.abort());
  await choice("Travel").click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expect(choice("Travel")).toBeChecked();
});

test("a choice that was saved but whose answer was lost isn't undone by the next", async ({
  page,
  request,
}) => {
  const id = await written(request, "Concert abroad");
  await category(request, "Piano");
  await category(request, "Travel");
  await page.goto(`/app/journal/${id}`);
  await page.route(`**/entries/${id}/categories`, async (route) => {
    await route.fetch();
    await route.abort("connectionreset");
  });
  await picker(page).getByRole("checkbox", { name: "Piano" }).click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expect(picker(page).getByRole("checkbox", { name: "Piano" })).toBeChecked();
  await page.unroute(`**/entries/${id}/categories`);
  await picker(page).getByRole("checkbox", { name: "Travel" }).check();
  await expect(page.getByText(CANT_REACH)).toBeHidden();
  await page.getByRole("link", { name: "Back to the journal" }).click();
  await expect(cards(page)).toHaveText([/Piano, Travel/]);
});
