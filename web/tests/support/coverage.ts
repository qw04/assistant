import { CoverageReport } from "monocart-coverage-reports";

/** The least share of the app's lines and branches that the browser tests run. Only goes up. */
export const LEAST = { lines: 99, branches: 96 };

/** `npm test` runs everything and measures; a run of some tests by hand doesn't. */
export const measuresCoverage = process.env.COVERAGE === "1";

/** Files that the bundler adds, with nothing of the app in them. */
const BUNDLERS = /\/(rolldown-runtime|modulepreload-polyfill)-/;

export function coverageReport(): CoverageReport {
  return new CoverageReport({
    name: "Web app",
    outputDir: "coverage",
    reports: ["console-details"],
    entryFilter: ({ url }: { url: string }) => url.includes("/app/assets/") && !BUNDLERS.test(url),
    sourceFilter: (path: string) => path.startsWith("src/") && !path.startsWith("src/gallery/"),
  });
}

export async function addCoverage(entries: object[]): Promise<void> {
  await coverageReport().add(entries);
}

/** Reports on everything measured so far, and fails if that is less than the least. */
export async function expectEnoughCoverage(): Promise<void> {
  const summary = (await coverageReport().generate())?.summary;
  for (const kind of ["lines", "branches"] as const) {
    const covered = Number(summary?.[kind].pct);
    if (!(covered >= LEAST[kind])) {
      throw new Error(
        `the tests cover ${covered.toString()}% of the ${kind}; ${LEAST[kind].toString()}% is the least`,
      );
    }
  }
}
