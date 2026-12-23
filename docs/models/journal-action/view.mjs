export const title = "An action in a journal entry (two devices)";
const isMade = (v) => Object.keys(v.made).length > 0;
export const state = (v) => {
  if (v.status === "waiting") return v.entry === "kept" ? "Waiting for your answer" : "Waiting, but its entry is deleted";
  if (v.status === "confirming") return isMade(v) ? "Confirmed and made, not yet noted" : "Confirmed, nothing made yet";
  return { confirmed: "Confirmed", dismissed: "Dismissed" }[v.status];
};
export const group = (v) => (["confirmed", "dismissed"].includes(v.status) ? "answered" : v.status);
export const colors = { waiting: "blue", confirming: "orange", answered: "teal" };
export const step = (action) => {
  if (action.startsWith("YouConfirm")) return "you confirm it, with or without changes";
  if (action.startsWith("Make")) return "the task or reminder is made";
  if (action.startsWith("Finish")) return "the action is marked as confirmed";
  if (action.startsWith("YouDismiss")) return "you dismiss it";
  if (action.startsWith("YouDeleteTheEntry")) return "you delete the entry";
  return null;
};
