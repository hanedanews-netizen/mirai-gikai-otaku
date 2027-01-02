// Usage: node audit.mjs titles.json
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { billType, types } from "./types.mjs";

const examples = JSON.parse(readFileSync(new URL("./examples.json", import.meta.url), "utf8"));
const old = s => s.endsWith("意見書") ? "意見書" : s.endsWith("条例") ? "条例" :
  s.includes("予算") ? "予算" : s.includes("契約") ? "契約" : "その他";
const empty = () => Object.fromEntries(types.map(k => [k, 0]));
const bucket = () => ({ n:0, changed:0, before:empty(), after:empty() });
const stats = {全国:bucket(),給食:bucket(),複数語:bucket()};
const comparisons = {};
const sample = new Map(examples.map(({year,code,number,title,expected,group}) => {
  const t = comparisons[group] ??= {n:0,before:0,after:0,matched:0};
  t.n++;
  if (expected === old(title)) t.before++;
  if (expected === billType(title)) t.after++;
  return [JSON.stringify([year,code,number,title]),t];
}));
const data = readFileSync(process.argv[2]);
const { rows } = JSON.parse(data);
for (const row of rows) {
  const title = row[3];
  if (typeof title !== "string") throw new Error("件名の列を確認してください");
  const key = JSON.stringify(row.slice(0,4));
  if (sample.has(key)) { sample.get(key).matched++; sample.delete(key); }
  const before = old(title), after = billType(title);
  const add = t => {
    t.n++;
    if (before !== after) t.changed++;
    t.before[before]++;
    t.after[after]++;
  };
  add(stats.全国);
  if (title.includes("給食")) add(stats.給食);
  if (types.slice(0,4).filter(k => title.includes(k)).length >= 2) add(stats.複数語);
}
console.log(JSON.stringify({sha256:createHash("sha256").update(data).digest("hex"),stats,comparisons}, null, 2));
