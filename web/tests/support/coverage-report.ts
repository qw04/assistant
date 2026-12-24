import { coverageReport, LEAST, measuresCoverage } from "./coverage.ts";

export default async function report(): Promise<void> {
  if (!measuresCoverage) return;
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
