/** The API could not be reached, or its answer was lost on the way. */
export class NoAnswer extends Error {}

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
    return (
      this.status === 409 && typeof this.detail === "string" && SAVED_OTHERWISE.test(this.detail)
    );
  }

  get detail(): unknown {
    return isRecord(this.body) ? this.body.detail : undefined;
  }
}

const SAVED_OTHERWISE =
  /\bwas already used for a different\b|\balready confirmed it with other details\b/;

/** What to tell the owner about anything that was thrown. */
export function inPlainWords(error: unknown): string {
  if (error instanceof NoAnswer) {
    return "The assistant can't be reached. Check your connection, then try again.";
  }
  if (!(error instanceof ApiFailure)) return "Something went wrong in the app. Try again.";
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
    const { type, msg, loc, ctx } = problem;
    if (typeof msg !== "string") return [];
    const field = Array.isArray(loc) ? (loc.at(-1) as unknown) : undefined;
    const reason = msg.replace(/^Value error, /, "");
    if (typeof field !== "string" || field === "body") return [reason];
    const name = field.replaceAll("_", " ");
    const limits = isRecord(ctx) ? ctx : {};
    if (type === "missing" || (type === "string_too_short" && limits.min_length === 1)) {
      return [`${name} is empty`];
    }
    if (type === "string_too_long") {
      return [`${name} is longer than ${String(limits.max_length)} characters`];
    }
    return [`${name}: ${reason}`];
  });
}

function asSentence(text: string): string {
  const start = text.charAt(0).toUpperCase() + text.slice(1);
  return /[.!?]$/.test(start) ? start : `${start}.`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
