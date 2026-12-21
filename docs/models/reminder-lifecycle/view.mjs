export const title = "Reminder lifecycle (two schedulers)";
export const state = (v) => {
  if (v.status === "scheduled") {
    if (v.lock !== "none") return "Claimed by a scheduler";
    return v.due ? "Due, waiting to fire" : "Scheduled";
  }
  return { fired: "Fired (reminder.due sent)", completed: "Completed", cancelled: "Cancelled" }[v.status];
};
export const group = (v) => (["completed", "cancelled"].includes(v.status) ? "done" : "open");
export const colors = { open: "blue", done: "teal" };
export const step = (action, from, to) => {
  if (action.startsWith("ClockReachesDueTime")) return "its due time arrives";
  if (action.startsWith("SchedulerClaims")) return "a scheduler claims it [row unlocked]";
  if (action.startsWith("SchedulerFires")) return "the scheduler fires it";
  if (action.startsWith("YouComplete")) return "you complete it";
  if (action.startsWith("YouCancel")) return "you cancel it";
  if (action.startsWith("YouSnooze")) return "you snooze it";
  return null;
};
