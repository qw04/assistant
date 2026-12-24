import type { FullConfig } from "@playwright/test";

import { expectEnoughCoverage, measuresCoverage } from "./coverage.ts";

/** One part of the tests can't reach the least alone: `npm run coverage` checks the parts together. */
export default async function report({ shard }: FullConfig): Promise<void> {
  if (measuresCoverage && !shard) await expectEnoughCoverage();
}
