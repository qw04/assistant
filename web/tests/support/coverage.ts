import { CoverageReport } from "monocart-coverage-reports";

/** The least share of the app's lines and branches that the browser tests run. Only goes up. */
export const LEAST = { lines: 97, branches: 91 };

/** `npm test` runs everything and measures; a run of some tests by hand doesn't. */
export const measuresCoverage = process.env.COVERAGE === "1";

export function coverageReport(): CoverageReport {
  return new CoverageReport({
    name: "Web app",
    outputDir: "coverage",
    reports: ["console-details"],
    entryFilter: (entry: { url: string }) => entry.url.includes("/app/assets/"),
    sourceFilter: (path: string) => path.startsWith("src/") && !path.startsWith("src/gallery/"),
  });
}

export async function addCoverage(entries: object[]): Promise<void> {
  await coverageReport().add(entries);
}
