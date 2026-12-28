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
