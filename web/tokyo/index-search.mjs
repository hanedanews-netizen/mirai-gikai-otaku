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

// Preserve the portal's operator information outside the hydrated Next root.
const home = fs.readFileSync("out/index.html","utf8");
const marker = '<script id="__NEXT_DATA__"';
if (!home.includes('data-hdi-operator="1"')) {
  if (!home.includes(marker)) throw Error("Missing portal footer anchor");
  fs.writeFileSync("out/index.html",home.replace(marker,`<footer style="display:block;padding:0 0 16px;margin:0;background:transparent;border:0"><div data-hdi-operator="1" role="group" aria-label="運営者情報" style="box-sizing:border-box;display:block;max-width:900px;margin:16px auto 0;padding:14px 16px;border-top:1px solid #cbd5df;background:#f5f8fb;color:#23394b;font:400 14px/1.8 system-ui,sans-serif;text-align:left;white-space:normal;overflow-wrap:anywhere"><strong>運営者情報</strong><br>媒体名　羽田ゆきまさ報道局<wbr>　代表・編集責任者　羽田ゆきまさ（筆名）<wbr>　活動拠点　東京都<br>事業内容　地方議会・選挙・行政に関する取材及び調査報道、公共情報の収集・分析・データベース化、情報公開と行政の効率化に資するウェブサイトの構築・運営及びソフトウェアの開発・提供。<br>お問い合わせ　<a style="color:#075a80;text-decoration:underline" href="https://money.hanedanews.com/contact/">お問い合わせフォーム</a></div></footer>`+marker));
}
