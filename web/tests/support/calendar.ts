/** What the calendar's tests share. */

import type { APIRequestContext, Locator, Page } from "@playwright/test";

import { expect, expectAccessible, expectNoSidewaysScroll } from "./test.ts";

export const FRIDAY_MORNING = "2027-01-08T08:00:00Z";

/** Sends something to the API as the owner's other devices would, and gives its answer. */
export async function send<Answer = unknown>(
  request: APIRequestContext,
  method: "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  data: object = {},
): Promise<Answer> {
  const response = await request.fetch(path, { method, data });
  expect(response.ok(), await response.text()).toBe(true);
  return (await (response.status() === 204 ? undefined : response.json())) as Answer;
}

export const setClock = (request: APIRequestContext, now: string) =>
  send(request, "POST", "/test/clock", { now });

export const setZone = (request: APIRequestContext, timezone: string) =>
  send(request, "PATCH", "/settings", { timezone });

export const addEvent = (
  request: APIRequestContext,
  title: string,
  starts_at: string,
  ends_at: string,
  more: { repeats?: "weekly"; last_day?: string } = {},
) => send<{ id: string }>(request, "POST", "/commitments", { title, starts_at, ends_at, ...more });

export async function expectFits(page: Page) {
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
}

export const heading = (page: Page) => page.getByRole("heading", { level: 1 });
export const link = (page: Page | Locator, name: string) =>
  page.getByRole("link", { name, exact: true });
export const timed = (place: Page | Locator) =>
  place.getByRole("list", { name: "With a time" }).getByRole("listitem");

/**
 * Opens an address beside `page`. Loading it in `page` instead would lose what was measured of the
 * test's coverage until then.
 */
export async function openBeside(page: Page, address: string): Promise<Page> {
  const beside = await page.context().newPage();
  await beside.goto(address);
  return beside;
}
