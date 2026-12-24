import type { Page } from "@playwright/test";

import { CANT_REACH, cards, category, written } from "./support/journal.ts";
import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const level = (page: Page, name: string) =>
  page.getByRole("group", { name: "Priority" }).getByRole("radio", { name });

test("a priority is set, changed and cleared", async ({ page, request }) => {
  const id = await written(request, "Call the tuner");
  const saved = async () => {
    const entry = (await (await request.get(`/entries/${id}`)).json()) as { add_ons: unknown };
    return entry.add_ons;
  };
  await page.goto(`/app/journal/${id}`);
  await expect(level(page, "None")).toBeChecked();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await level(page, "High").check();
  await expect.poll(saved).toEqual({ priority: { level: "high" } });
  await level(page, "Low").check();
  await expect.poll(saved).toEqual({ priority: { level: "low" } });
  await page.reload();
  await expect(level(page, "Low")).toBeChecked();
  await level(page, "None").check();
  await expect.poll(saved).toEqual({});

  await page.route("**/add-ons/priority", (route) => route.abort());
  await level(page, "High").click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expect(level(page, "None")).toBeChecked();
});

test("entries are sorted by priority, unless the add-on is off", async ({ page, request }) => {
  const ranked = async (text: string, to?: string) => {
    const id = await written(request, text);
    if (to) await request.put(`/entries/${id}/add-ons/priority`, { data: { level: to } });
    return id;
  };
  const tuner = await ranked("Call the tuner", "high");
  await ranked("Buy strings", "low");
  await ranked("Practise scales", "high");
  await ranked("Book a lesson", "normal");
  await ranked("A quiet day");
  await category(request, "Piano", tuner);

  await page.goto("/app/journal");
  await page.getByLabel("Order").selectOption("Highest priority first");
  await expect(cards(page)).toHaveText([
    /Practise scales/,
    /Call the tuner.*High priority · Piano/,
    /Book a lesson/,
    /Buy strings/,
    /A quiet day/,
  ]);
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "High priority",
    "Normal priority",
    "Low priority",
    "No priority",
  ]);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await request.put("/add-ons/priority", { data: { on: false } });
  await cards(page).first().getByRole("link").click();
  await page.getByRole("link", { name: "Back to the journal" }).click();
  await expect(cards(page)).toHaveText([/quiet/, /lesson/, /scales/, /strings/, /tuner/]);
  await expect(page.getByLabel("Order")).toHaveValue("newest");
  await expect(page.getByRole("main")).not.toContainText(/priority/i);
  await cards(page).last().getByRole("link").click();
  await expect(page.getByRole("heading", { name: "Categories" })).toBeVisible();
  await expect(page.getByRole("main")).not.toContainText(/priority/i);
});
