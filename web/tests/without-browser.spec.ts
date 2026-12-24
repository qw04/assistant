import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { ApiFailure, inPlainWords, reasonsByField } from "../src/shared/api/failure.ts";
import { clockAt, instantAt, shown, shownDay } from "../src/shared/time.ts";
import { periodOf } from "../src/views/calendar/periods.ts";
import { TOKEN } from "./support/gateway.ts";

test("a moment is shown on the clock of the time zone", () => {
  const instant = "2027-01-09T19:30:00Z";
  expect(shown(instant, "Europe/London", "day and time")).toBe("Sat 9 Jan 2027, 19:30");
  expect(shown(instant, "Asia/Kolkata", "day")).toBe("Sun 10 Jan 2027");
  expect(shown(instant, "Asia/Kolkata", "time")).toBe("01:00");
  expect(shown("2027-01-09T00:05:00Z", "Europe/London", "time")).toBe("00:05");
});

test("a whole day is the same day everywhere", () => {
  expect(shownDay("2027-01-09")).toBe("Sat 9 Jan 2027");
});

test("what the clock says becomes an instant", () => {
  const cases = [
    ["2027-01-09T09:00", "Europe/London", "2027-01-09T09:00:00.000Z"],
    ["2027-07-09T09:00", "Europe/London", "2027-07-09T08:00:00.000Z"],
    ["2027-07-09T09:00", "Asia/Kolkata", "2027-07-09T03:30:00.000Z"],
    ["2027-03-28T00:59", "Europe/London", "2027-03-28T00:59:00.000Z"],
    ["2027-03-28T02:00", "Europe/London", "2027-03-28T01:00:00.000Z"],
    ["2027-03-14T03:00", "America/New_York", "2027-03-14T07:00:00.000Z"],
    // The clock says this twice: the first time counts.
    ["2027-10-31T01:30", "Europe/London", "2027-10-31T00:30:00.000Z"],
  ] as const;
  for (const [clock, zone, instant] of cases) {
    expect(instantAt(clock, zone), `${clock} in ${zone}`).toBe(instant);
    expect(clockAt(instant, zone)).toBe(clock);
  }
  // The clock never says this: it goes from 01:00 to 02:00.
  expect(instantAt("2027-03-28T01:30", "Europe/London")).toBe("2027-03-28T01:30:00.000Z");
});

test("weeks start on Monday, and a month is shown in whole weeks", () => {
  expect(periodOf("week", "2027-01-03")).toMatchObject({ first: "2026-12-28", last: "2027-01-03" });
  expect(periodOf("week", "2027-01-04")).toMatchObject({ first: "2027-01-04", last: "2027-01-10" });
  const cases = [
    ["2027-01-31", "2027-01-31", "2026-12-28", "2027-01-31"],
    ["2028-02-01", "2028-02-29", "2028-01-31", "2028-03-05"],
    ["2026-12-15", "2026-12-31", "2026-11-30", "2027-01-03"],
    // Six weeks, the most that can be read at once.
    ["2027-05-09", "2027-05-31", "2027-04-26", "2027-06-06"],
  ] as const;
  for (const [day, last, firstShown, lastShown] of cases) {
    const month = periodOf("month", day);
    expect(month.last).toBe(last);
    expect([month.days[0], month.days.at(-1)]).toEqual([firstShown, lastShown]);
  }
  expect(periodOf("month", "2027-05-09").days).toHaveLength(42);
});

test("failures are told in plain words", () => {
  const cases: [unknown, string][] = [
    [new ApiFailure(404, { detail: "reminder not found" }), "Reminder not found."],
    [
      new ApiFailure(422, {
        detail: [
          { type: "missing", loc: ["body", "due_at"], msg: "Field required" },
          {
            type: "string_too_long",
            loc: ["body", "title"],
            msg: "String should have at most 200 characters",
            ctx: { max_length: 200 },
          },
          {
            type: "greater_than",
            loc: ["body", "break_minutes"],
            msg: "Input should be more than 0",
          },
          { type: "settings", loc: ["body"], msg: "Value error, the day ends before it starts" },
        ],
      }),
      "Due at is empty. Title is longer than 200 characters. Break minutes: Input should be more than 0. The day ends before it starts.",
    ],
    [
      new ApiFailure(500, "Internal Server Error"),
      "Something went wrong in the assistant. Try again.",
    ],
    [new ApiFailure(422, { detail: [{}] }), "Something went wrong in the assistant. Try again."],
    [new Error("a mistake of ours"), "Something went wrong in the app. Try again."],
  ];
  for (const [failure, words] of cases) expect(inPlainWords(failure)).toBe(words);
});

test("a refusal is split into what belongs next to a field and the rest", () => {
  const start = { loc: ["body", "hours", "monday", "start"], msg: "Value error, must be earlier" };
  const other = { loc: ["body", "hours_total"], msg: "is too much" };
  const fields = ["hours.monday", "hours"] as const;

  const all = reasonsByField(new ApiFailure(422, { detail: [start] }), fields);
  expect(all).toEqual({ reasons: { "hours.monday": "Must be earlier." }, rest: null });

  const some = reasonsByField(new ApiFailure(422, { detail: [start, other, {}] }), fields);
  expect(some.reasons).toEqual({ "hours.monday": "Must be earlier." });
  expect(inPlainWords(some.rest)).toBe("Hours total: is too much.");

  for (const failure of [
    new ApiFailure(422, { detail: [other] }),
    new ApiFailure(404, { detail: "not found" }),
    new Error("a mistake of ours"),
    null,
  ]) {
    expect(reasonsByField(failure, fields)).toEqual({ reasons: {}, rest: failure });
  }
});

test("neither the API token nor the gallery is in the built app", () => {
  const folder = test.info().outputPath("dist");
  execFileSync("npm", ["run", "build", "--", "--outDir", folder], {
    env: { ...process.env, API_TOKEN: TOKEN },
  });
  const files = readdirSync(folder, { recursive: true, withFileTypes: true }).filter((each) =>
    each.isFile(),
  );
  expect(files.map(({ name }) => name)).toContain("index.html");
  expect(files.map(({ name }) => name)).not.toContain("gallery.html");
  for (const { parentPath, name } of files) {
    expect(readFileSync(`${parentPath}/${name}`, "utf8")).not.toContain(TOKEN);
  }
});
