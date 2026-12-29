import fs from "node:fs";
import path from "node:path";
import districts from "./districts.json";
import regions from "./regions.json";

export function codes() {
  return Object.keys(JSON.parse(fs.readFileSync(path.join(process.cwd(), "councils.json"), "utf8"))).sort();
}

export function loadWard(code) {
  if (!/^\d{5}$/.test(code) || !regions[code.slice(0,2)]) throw Error(code);
  const w = JSON.parse(fs.readFileSync(path.join(process.cwd(),code,"ward.json"), "utf8"));
  if (w.code !== code || !(code.endsWith("000") ? w.name === regions[code.slice(0,2)] : /[区市町村]$/.test(w.name)) || !w.url.startsWith("https://")) throw Error(code);
  return w;
}

export function directory(pref) {
  return codes().filter(c => c.startsWith(pref)).map(c => {
    const { code, name, bills, titleIndex, sources, pdfFocus } = loadWard(c);
    const aliases = Object.entries(districts).filter(([id,n]) =>
      id.startsWith(pref) && name.endsWith("市") && n.startsWith(name)
    );
    const region = code.endsWith("000") ? 0 : pref === "13" ? (code < "13200" ? 1 : code < "13300" ? 2 : code < "13361" ? 3 : 4)
      : name.endsWith("市") ? 1 : name.endsWith("町") ? 2 : 3;
    const label = pdfFocus ? "PDF中心" : bills.length ? "議案検索" : titleIndex?.length ? "議案名検索" : "外部検索";
    const date = new Date(Date.now()+9*3600000);
    const fiscal = ["13107","13118"].includes(code);
    const end = date.getUTCFullYear() - Number(fiscal && date.getUTCMonth()<3);
    const refs = new Map(sources.map(s=>[s.url,s.year]));
    const counts = new Map();
    for (const b of [...bills,...(titleIndex || [])]) {
      const y = refs.get(b.source);
      counts.set(y,(counts.get(y)||0)+1);
    }
    const years = Array.from({length:5},(_,i)=>end-i);
    const documents = new Set(sources.map(s=>s.year));
    const coverage = years.map(y=>[y,counts.get(y)||0,documents.has(y)]);
    return { name, code, aliases, region, label, coverage, fiscal };
  });
}
