// A search result has a different denominator from our catalogue.
const results=new Set(["enacted","rejected","承認","同意","認定","適任","原案同意","原案認定","原案承認","原案可決及び認定","撤回","取下げ","延期","廃案"]);
export const settled = s => results.has(s);
export const periodLength = 6;
export function recentPeriod(end, includePreviousFiscalYear=false) {
  return Array.from({length:periodLength+Number(includePreviousFiscalYear)},(_,i)=>end-i);
}
export function rowYears(year,code,end,early) {
  const last = end - Number(early && (code==="13107" || code==="13118"));
  return year > last-periodLength && year<=last;
}
export function nationalScope(index,end,early,year="") {
  const titles=new Set(), decisions=new Set();
  for (const [y,code,,,,status] of index.rows) {
    if ((year && +year!==y) || !rowYears(y,code,end,early)) continue;
    titles.add(code);
    if (settled(status)) decisions.add(code);
  }
  const codes=Object.keys(index.councils);
  const count=year?codes.filter(c=>rowYears(+year,c,end,early)).length:codes.length;
  return {count,excluded:codes.length-count,titles:titles.size,decisions:decisions.size};
}
export function yearRows(years,titles,sources) {
  return years.map(year=>{
    const docs=sources.filter(d=>d.year===year);
    const all=titles.filter(t=>t.year===year);
    return {year, docs:docs.length, titles:all.length, decisions:all.filter(t=>settled(t.status)).length,
      checked:docs.map(s=>s.checked).filter(d=>/^\d{4}-\d{2}-\d{2}$/.test(d)).sort().at(-1)||null};
  });
}
export function pathsToRecords(ward,extra) {
  // Only describe the document or entry point. An index is not proof of full text.
  const links = [...(ward.guides||[]),...extra.map(e=>({url:e.url,title:e.type}))];
  const unique = new Set();
  return links.filter(({url,title})=>{
    if (!/^https:\/\//.test(url)||!/(議事録|会議録|議会録|審査報告|委員会審査|議会だより|議会便り|議会報|議会広報|ぎかいだより|賛否表)/.test(title)||unique.has(url))return false;
    unique.add(url);return true;
  }).map(({url,title})=>({url,title}));
}
