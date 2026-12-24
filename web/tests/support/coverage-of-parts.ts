import { expectEnoughCoverage } from "./coverage.ts";

// `npm run coverage` runs this, once coverage/.cache holds what every part of the tests measured.
await expectEnoughCoverage();
