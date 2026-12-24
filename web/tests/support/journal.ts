import type { APIRequestContext, Locator, Page } from "@playwright/test";

import { expect } from "./test.ts";

export const CANT_REACH = "The assistant can't be reached. Check your connection, then try again.";

export const cards = (page: Page) => page.getByRole("main").getByRole("listitem");
export const messages = (page: Page) => page.getByRole("status", { name: "Messages" });

/** Adds an entry as if it were written at `at`. */
export async function written(
  request: APIRequestContext,
  entry: string,
  at?: string,
): Promise<string> {
  if (at !== undefined) await request.post("/test/clock", { data: { now: at } });
  const answer = await request.post("/entries", { data: { text: entry } });
  expect(answer.status()).toBe(201);
  return ((await answer.json()) as { id: string }).id;
}

/** Adds a category with these entries in it. */
export async function category(
  request: APIRequestContext,
  name: string,
  ...entryIds: string[]
): Promise<string> {
  const answer = await request.post("/categories", { data: { name } });
  expect(answer.status()).toBe(201);
  const { id } = (await answer.json()) as { id: string };
  for (const entryId of entryIds) {
    const entry = (await (await request.get(`/entries/${entryId}`)).json()) as {
      categories: { id: string }[];
    };
    const ids = [...entry.categories.map((each) => each.id), id];
    const filed = await request.put(`/entries/${entryId}/categories`, {
      data: { category_ids: ids },
    });
    expect(filed.status()).toBe(200);
  }
  return id;
}

/** A real picture. Not a screenshot, which adds a style that the app's rules refuse in Safari. */
export async function picture(page: Page, name: string) {
  const address = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.getContext("2d")?.fillRect(0, 0, 300, 150);
    return canvas.toDataURL("image/jpeg");
  });
  const buffer = Buffer.from(address.replace(/^.*,/, ""), "base64");
  return { name, mimeType: "image/jpeg", buffer };
}

/** Picks words as a mouse, a finger or the keyboard would: the browser sees a selection. */
export async function pick(field: Locator, picked: string): Promise<void> {
  await field.focus();
  await field.evaluate((element: HTMLTextAreaElement, sought) => {
    const start = element.value.indexOf(sought);
    element.setSelectionRange(start, start + sought.length);
  }, picked);
}
