import { useState } from "react";
import Link from "next/link";
import regions from "./regions.json";
import districts from "./districts.json";

const clean = text => text.normalize("NFKC").replace(/\s/g, "");
export default function Finder({ councils }) {
  const [input, setInput] = useState("");
  const [limit, setLimit] = useState(12);
  const q = clean(input);
  const matches = [];
  if (q) {
    const aliases = Object.entries(districts).filter(([id,name]) =>
      id === q || (regions[id.slice(0,2)] + name).includes(q));
    for (const [code,name] of councils) {
      const pref = regions[code.slice(0,2)];
      const full = (code.endsWith("000") ? "" : pref) + name + "議会";
      const exact = [name, name+"議会",code,full].includes(q);
      const district = !full.includes(q) && name.endsWith("市") &&
        aliases.find(([id,n]) => id.slice(0,2)===code.slice(0,2) && n.startsWith(name));
      if (exact || full.includes(q) || district)
        matches.push({code,name,pref,district,rank:exact ? 0 : name.includes(q) ? 1 : 2});
    }
    matches.sort((a,b)=>a.rank-b.rank);
  }
  return <section className="finder">
    <h2><label htmlFor="find-place">自治体名から議会を探す</label></h2>
    <input type="search" id="find-place" placeholder="例　あま市、府中、13111" value={input}
      onChange={e=>{setInput(e.target.value);setLimit(12);}} />
    <p className="notice" role="status">{!q ? "都道府県がわからなくても、名前の一部や自治体コードで全国から探せます。" :
      matches.length ? matches.length+"議会が見つかりました" : "該当する議会がありません。名前を短くしてお試しください。"}</p>
    {q && <div className="place-results">{matches.slice(0,limit).map(({code,name,pref,district}) =>
      <Link key={code} href={"/"+code+"/"} prefetch={false}>
        <small>{pref}　{code}</small><strong>{name}議会 →</strong>
        {district && <small>{district[1]}は市議会に掲載</small>}
      </Link>)}</div>}
    {matches.length>limit && <button onClick={()=>setLimit(limit+24)}>さらに表示</button>}
  </section>;
}
