export const title = "A block in a day plan, and its check-in (two clients)";
const outOfDate = (v) => v.recent && ["missed", "overran"].includes(v.answer);
export const state = (v) => {
  if (!v.started) {
    const versions = Object.values(v.history);
    return versions.at(-1) === "gone" ? "Not in the plan" : "Planned";
  }
  if (outOfDate(v)) return "Out of date";
  if (v.answer === "none") return "Started, no answer yet";
  return "Answered, and the plan holds";
};
export const group = (v) => (!v.started ? "can change" : outOfDate(v) ? "marked" : "fixed");
export const colors = { "can change": "blue", fixed: "teal", marked: "orange" };
export const step = (action, from, to) => {
  if (action.startsWith("BlockStarts")) return "its start arrives";
  if (action.startsWith("ClientSubmits") || action.startsWith("ClientRestores"))
    return "a new or restored plan is accepted [made from the current version]";
  if (action.startsWith("YouCloseTheTask")) return "you close its task";
  if (action.startsWith("YouCheckIn"))
    return to.answer === "fine" ? "you say it went fine" : "you say it was missed or overran";
  return null;
};
