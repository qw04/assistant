/** What the calendar's tests share. */

import type { APIRequestContext, Locator, Page } from "@playwright/test";

import { send } from "./send.ts";
import { expectAccessible, expectNoSidewaysScroll } from "./test.ts";

export const FRIDAY_MORNING = "2027-01-08T08:00:00Z";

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

/** A calendar file with these events, each an hour long. */
export function ics(...events: [title: string, start: string][]): string {
  const lines = events.flatMap(([title, start]) => [
    "BEGIN:VEVENT",
    `UID:${title}`,
    `DTSTART:${start}`,
    "DURATION:PT1H",
    `SUMMARY:${title}`,
    "END:VEVENT",
  ]);
  return ["BEGIN:VCALENDAR", "VERSION:2.0", ...lines, "END:VCALENDAR", ""].join("\r\n");
}

/** A calendar file to choose, as if from the disk. */
export const calendarFile = (content: string) => ({
  name: "family.ics",
  mimeType: "text/calendar",
  buffer: Buffer.from(content),
});
