import { readdirSync, readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { ApiFailure, inPlainWords } from "../src/shared/api/failure.ts";
import { clockAt, instantAt, shown } from "../src/shared/time.ts";
import { TOKEN } from "./support/gateway.ts";

test("a moment is shown on the clock of the time zone", () => {
  const instant = "2027-01-09T19:30:00Z";
  expect(shown(instant, "Europe/London", "day and time")).toBe("Sat 9 Jan 2027, 19:30");
  expect(shown(instant, "Asia/Kolkata", "day")).toBe("Sun 10 Jan 2027");
  expect(shown(instant, "Asia/Kolkata", "time")).toBe("01:00");
  expect(shown("2027-01-09T00:05:00Z", "Europe/London", "time")).toBe("00:05");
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

test("failures are told in plain words", () => {
  const cases: [unknown, string][] = [
    [new ApiFailure(404, { detail: "reminder not found" }), "Reminder not found."],
    [
      new ApiFailure(422, {
        detail: [
          { type: "missing", loc: ["body", "due_at"], msg: "Field required" },
          { type: "settings", loc: ["body"], msg: "Value error, the day ends before it starts" },
        ],
      }),
      "Due at: Field required. The day ends before it starts.",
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

test("the API token is not in the built app", () => {
  // `npm test` sets it while building, as a developer's own .env would.
  expect(process.env.API_TOKEN).toBe(TOKEN);
  const files = readdirSync("dist-test", { recursive: true, withFileTypes: true });
  for (const file of files.filter((each) => each.isFile())) {
    expect(readFileSync(`${file.parentPath}/${file.name}`, "utf8")).not.toContain(TOKEN);
  }
});
