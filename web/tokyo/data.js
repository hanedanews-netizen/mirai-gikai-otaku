import { settled } from "./insights/coverage.mjs";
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
    const counts = new Map(), decisions=new Map();
    for (const b of [...bills,...(titleIndex || [])]) {
      const y = refs.get(b.source);
      counts.set(y,(counts.get(y)||0)+1);
      if(settled(b.status)) decisions.set(y,(decisions.get(y)||0)+1);
    }
    const years = Array.from({length:5},(_,i)=>end-i);
    const documents = new Set(sources.map(s=>s.year));
    const coverage = years.map(y=>[y,counts.get(y)||0,documents.has(y),decisions.get(y)||0]);
    return { name, code, aliases, region, label, coverage, fiscal };
  });
}

// These files stay on the build host. Only the selected public fields flow
// through getStaticProps. Never read from the crawler's review directory.
let registry;
function resources() {
  if (!registry) {
    const read = (name) => JSON.parse(fs.readFileSync(
      path.join(process.cwd(), "topics", name === "cases" ? "evidence" : "finance", name + ".json"), "utf8"));
    const finance = read("finance");
    const sources = read("sources");
    const annual = read("annual");
    for (const code of Object.keys(finance)) Object.assign(finance[code],annual.finance[code]);
    Object.assign(sources,annual.sources);
    const cases = read("cases");
    const years = Object.keys(finance["01000"]).filter(k=>/^\d{4}$/.test(k)).sort().slice(-2);
    if (years.length !== 2) throw Error("Missing comparison years");
    registry = {finance, sources, cases, years};
  }
  return registry;
}

export function councilResources(code) {
  const {finance, sources, cases, years} = resources();
  const toYear = year => {
    const f = finance[code][year];
    const fee = sources[f.feeSource], total = sources[f.totalSource];
    return {
      year, fee:f.fee, total:f.total, population:f.population, index:fee.index,
      feeURL:fee.url, feeCell:f.feeCell, totalURL:total.url, totalCell:f.totalCell,
      populationURL:sources[f.populationSource || f.totalSource].url, populationCell:f.populationCell, retrieved:fee.retrievedAt.slice(0,10)
    };
  };
  const history = Object.keys(finance[code]).filter(y=>/^\d{4}$/.test(y)&&!years.includes(y)).sort().reverse().map(toYear);
  return {yearsData:years.map(toYear), history, records:cases.filter(item=>item.code===code)};
}

export function nationalResources(all) {
  const {finance, cases, years} = resources();
  const scope = new Set(all);
  return {
    years,
    amounts:all.map(code=>years.map(year=>finance[code][year].fee)),
    reviewed:cases.filter(row=>scope.has(row.code)).map(({code,kind,body,result,date,target})=>[code,kind,body,result,date,target])
  };
}

// Statistics are keyed by council code, never by locality name or array position.
let statistics;
export function councilInsights(code) {
  if (!statistics) {
    const read = (dir,name)=>JSON.parse(fs.readFileSync(
      path.join(process.cwd(),dir,name+".json"),"utf8"));
    const donated=read("insights/donation","sources");
    const projections=read("insights/population","sources");
    statistics={
      donations:read("insights/donation","data"),
      people:read("insights/population","data"),
      district:read("insights/population","hamadori"),
      extra:read("topics","extra"),
      donationIndex:donated.index.url, receipt:donated.receipt.url, tax:donated.tax.url,
      donationDate:donated.receipt.retrievedAt.slice(0,10),
      taxDate:donated.tax.retrievedAt.slice(0,10),
      projectionIndex:projections.total.index, projectionDate:projections.total.retrieved,
      projectionLinks:["total","young","older"].map(key=>projections[key].url)
    };
  }
  const {donations,people,district,extra,...refs}=statistics;
  const joint=district.members.includes(code);
  if (!donations[code]||joint!==(people[code]===null)||!(code in people)) throw Error("原典と議会の不一致 "+code);
  return {gift:donations[code],population:joint?district:people[code],joint,refs,extra:extra[code]||[]};
}

let petitionGroups;
export function petitionPreview(code) {
  if (!petitionGroups) {
    const file = path.join(process.cwd(),"public/petitions.json");
    petitionGroups = new Map();
    if (fs.existsSync(file)) for (const r of JSON.parse(fs.readFileSync(file)).rows) {
      if (!petitionGroups.has(r[0])) petitionGroups.set(r[0],[]);
      petitionGroups.get(r[0]).push(r);
    }
  }
  const rows = petitionGroups.get(code) || [];
  const years=[...new Set(rows.map(r=>r[2]))].sort();
  return {count:rows.length,latest:rows.slice(0,5),years,kinds:["請願","陳情","要望書"].map(k=>rows.filter(r=>r[3]===k).length)};
}
