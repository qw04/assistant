/** The API answered, but not with what was asked for. `body` is what it sent. */
export class ApiFailure extends Error {
  constructor(
    readonly status: number,
    readonly body: unknown,
  ) {
    super(`the API answered ${status.toString()}`);
  }

  /** Sending the same again would get the same answer. */
  get isRefusal(): boolean {
    return this.status < 500;
  }

  /** An earlier try did save, though its answer was lost, and what is sent has changed since. */
  get isSavedAlready(): boolean {
    return this.status === 409 && typeof this.detail === "string" && ID_TAKEN.test(this.detail);
  }

  get detail(): unknown {
    return isRecord(this.body) ? this.body.detail : undefined;
  }
}

const ID_TAKEN = /\bwas already used for a different\b/;

/** What to tell the owner about anything that was thrown. */
export function inPlainWords(error: unknown): string {
  if (!(error instanceof ApiFailure)) {
    // `fetch` throws a TypeError when it gets no answer at all.
    return error instanceof TypeError
      ? "The assistant can't be reached. Check your connection, then try again."
      : "Something went wrong in the app. Try again.";
  }
  if (error.status === 401) return "You aren't signed in.";
  if (error.isSavedAlready) {
    return "This was already saved, as it was before your last changes. Load the page again to see it, or save again to add this as another one.";
  }
  const reasons = reasonsIn(error.detail);
  return reasons.length > 0
    ? reasons.map(asSentence).join(" ")
    : "Something went wrong in the assistant. Try again.";
}

/** The API gives its reason as a text, or as a list of problems that each say where they are. */
function reasonsIn(detail: unknown): string[] {
  if (typeof detail === "string") return [detail];
  if (!Array.isArray(detail)) return [];
  return detail.filter(isRecord).flatMap((problem) => {
    if (typeof problem.msg !== "string") return [];
    const reason = problem.msg.replace(/^Value error, /, "");
    const field = Array.isArray(problem.loc) ? (problem.loc.at(-1) as unknown) : undefined;
    return typeof field === "string" && field !== "body"
      ? [`${field.replaceAll("_", " ")}: ${reason}`]
      : [reason];
  });
}

function asSentence(text: string): string {
  const start = text.charAt(0).toUpperCase() + text.slice(1);
  return /[.!?]$/.test(start) ? start : `${start}.`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
