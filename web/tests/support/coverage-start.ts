import { coverageReport, measuresCoverage } from "./coverage.ts";

export default function start(): void {
  if (measuresCoverage) coverageReport().cleanCache();
}
