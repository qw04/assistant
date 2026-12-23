export const title = "An action in a journal entry (two devices)";
const isMade = (v) => Object.keys(v.made).length > 0;
export const state = (v) => {
  if (v.status === "waiting") return v.entry === "kept" ? "Waiting for your answer" : "Waiting, but its entry is deleted";
  if (v.status === "confirming") return isMade(v) ? "Confirmed and made, not yet noted" : "Confirmed, nothing made yet";
  if (v.status === "undoing") return v.removed ? "Undone and taken back, not yet noted" : "Undone, nothing taken back yet";
  return { confirmed: "Confirmed", dismissed: "Dismissed", replaced: "Replaced" }[v.status];
};
export const group = (v) =>
  ({ waiting: "waiting", confirming: "cut short if it stops here", undoing: "cut short if it stops here" })[v.status] ?? "settled";
export const colors = { waiting: "blue", "cut short if it stops here": "orange", settled: "teal" };
export const step = (action) => {
  if (action.startsWith("YouConfirm") || action.startsWith("ReadingAddsIt")) return "you confirm it, or a reading adds it without asking";
  if (action.startsWith("Make")) return "the task or reminder is made";
  if (action.startsWith("FinishUndo")) return "the action is marked as dismissed";
  if (action.startsWith("Finish(") || action === "Finish") return "the action is marked as confirmed";
  if (action.startsWith("YouUndo")) return "you undo it";
  if (action.startsWith("Remove")) return "the task is deleted or the reminder cancelled";
  if (action.startsWith("YouDismiss")) return "you dismiss it";
  if (action.startsWith("ReadingReplacesIt")) return "a newer reading no longer has it";
  if (action.startsWith("YouDeleteTheEntry")) return "you delete the entry";
  return null;
};
