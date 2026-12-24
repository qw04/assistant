import { CoverageReport } from "monocart-coverage-reports";

/** The least share of the app's lines and branches that the browser tests run. Only goes up. */
export const LEAST = { lines: 98, branches: 95 };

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
