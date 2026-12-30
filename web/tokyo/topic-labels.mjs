// Title matches are navigation aids. They must never determine the outcome.
export const themes = ["公共施設", "付帯決議"];
import patterns from "./topics/labels.json";
const facilities = new RegExp(patterns.facilities);
const change = new RegExp(patterns.change);
export function topicMatch(name, topic) {
  const s = name.normalize("NFKC").replace(/\s+/g, "").replace(/帶/g, "帯");
  if (topic === "付帯決議") return /[付附]帯決議/.test(s);
  if (topic === "公共施設") {
    return /指定管理者の指定/.test(s) || (facilities.test(s) && change.test(s));
  }
  return false;
}
