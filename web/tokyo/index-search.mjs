// Run after static export. Keep the cross-council index off the initial page.
import fs from "node:fs";
const read = path => JSON.parse(fs.readFileSync(path, "utf8"));
const rows = [], urls = [], councils = {};
for (const code of Object.keys(read("councils.json")).sort()) {
  const w = read(code + "/ward.json");
  const sources = new Map(w.sources.map(s => [s.url, s.year]));
  const ids = new Map();
  councils[code] = w.name;
  for (const b of [...w.bills, ...(w.titleIndex || [])]) {
    if (!sources.has(b.source) || !b.name) throw Error(code);
    if (!ids.has(b.source)) ids.set(b.source, urls.push(b.source)-1);
    rows.push([sources.get(b.source), code, b.number, b.name, ids.get(b.source), b.status || "candidate"]);
  }
}
rows.sort((a,b) => b[0]-a[0]);
fs.writeFileSync("out/titles.json", JSON.stringify({rows,urls,councils}));

fs.mkdirSync("out/regions",{recursive:true});
for(const pref of Object.keys(read("regions.json"))){
  const refs=[], local=new Map();
  const selected=rows.filter(r=>r[1].startsWith(pref)).map(([y,c,n,t,i,k])=>{
    if(!local.has(i))local.set(i,refs.push(urls[i])-1);
    return [y,c,n,t,local.get(i),k];
  });
  fs.writeFileSync("out/regions/"+pref+".json", JSON.stringify({rows:selected,urls:refs,councils:Object.fromEntries(Object.entries(councils).filter(([c])=>c.startsWith(pref)))}));
}

const paths = ["", ...Object.keys(read("regions.json")), ...Object.keys(councils)];
fs.writeFileSync("out/sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
  paths.map(code => "<url><loc>https://hanedanews.com/gikai/" + (code ? code + "/" : "") + "</loc></url>").join("\n") + "\n</urlset>");

// Kept separate from the title index so ordinary searches do not fetch statistics.
const donations=read("insights/donation/data.json");
const projections=read("insights/population/data.json");
const comparison=Object.fromEntries(Object.keys(councils).map(code=>{
  const {received,cost,deduction,proxy}=donations[code];
  const p=projections[code];
  return [code,{received,cost,deduction,proxy,people:p?[p.total,p.young,p.older]:null}];
}));
fs.writeFileSync("out/insights.json",JSON.stringify({version:1,comparison}));
