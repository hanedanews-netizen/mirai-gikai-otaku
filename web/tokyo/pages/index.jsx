import Petitions from "../Petitions";
import {TypeSelect,TypeLabel,parseType,Scope} from "../insights/Search";
import {billType} from "../insights/classify/types.mjs";
import {nationalScope,rowYears} from "../insights/coverage.mjs";
import {Comparison} from "../insights/Statistics";
import OtherSites from "../OtherSites";
import { Actions, Theme, Tags, themeMatch, readLink, kindLabel } from "../tools";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/router";
import Link from "next/link";
import Frame from "../frame";
import regions from "../regions.json";
import { NationalTopics } from "../Topics";
import Finder from "../Finder";
import { codes, loadWard, nationalResources } from "../data";

export function getStaticProps() {
  const all = codes();
  const prefs = Object.keys(regions).sort().map(id => ({
    id, count: all.filter(code => code.startsWith(id) && !code.endsWith("000")).length,
  }));
  const areas = [
    { name: "北海道・東北", items: prefs.filter(p => p.id < "08") },
    { name: "関東", items: prefs.filter(p => p.id >= "08" && p.id <= "14") },
    { name: "中部・北陸・信越・三重", items: prefs.filter(p => p.id >= "15" && p.id <= "24") },
    { name: "関西", items: prefs.filter(p => p.id >= "25" && p.id <= "30") },
    { name: "中国", items: prefs.filter(p => p.id >= "31" && p.id <= "35") },
    { name: "四国", items: prefs.filter(p => p.id >= "36" && p.id <= "39") },
    { name: "九州・沖縄", items: prefs.filter(p => p.id >= "40") },
  ];
  const end = new Date(Date.now()+9*3600000).getUTCFullYear();
  return { props: { resource:nationalResources(all), councils: all.map(c=>[c,loadWard(c).name]), areas, total: all.length, end, early:new Date(Date.now()+9*3600000).getUTCMonth()<3 } };
}

export default function Home({ resource, councils, areas, total, end, early }) {
  const {basePath} = useRouter();
  const [data, loaded] = useState(null);
  const [query, search] = useState("");
  const [limit, expand] = useState(20);
  const [state, status] = useState("");
  const [filters,change]=useState({pref:"",year:"",kind:"",theme:"",q:"",type:""});
  const [active,run]=useState(null);
  const request=useRef(0);
  const edit=(k,v)=>change({...filters,[k]:v});
  async function submit(x) {
    const n=++request.current;
    search(x.q.normalize("NFKC").trim());
    expand(20);run(x);
    if(data?.pref===x.pref){status("");return;}
    status("検索中…");
    try {
      const response=await fetch(basePath+(x.pref?"/regions/"+x.pref+".json":"/titles.json"));
      if(!response.ok)throw Error();
      const value=await response.json();
      if(n===request.current){loaded({...value,pref:x.pref});status("");}
    } catch {if(n===request.current)status("検索データを読み込めませんでした。もう一度お試しください。");}
  }
  useEffect(()=>{
    function restore(){
      const x=readLink();
      if(x.search!=="1")return;
      const f={pref:Object.hasOwn(regions,x.pref)?x.pref:"",q:x.q||"",year:x.year||"",kind:x.kind||"",theme:x.theme||"",type:parseType(x.type)};
      change(f);submit(f);document.getElementById("national")?.scrollIntoView();
    }
    restore();window.addEventListener("hashchange",restore);
    return ()=>window.removeEventListener("hashchange",restore);
  },[]);
  const valid=!!(data && active && data.pref===active.pref);
  const scope=useMemo(()=>valid?nationalScope(data,end,early,active.year):null,[data,valid,end,early,active?.year]);
  const hits=useMemo(()=>{
    if(!valid) return [];
    const terms=query.split(/\s+/);
    return data.rows.filter(([year,code,no,name,,kind])=>{
      if(!rowYears(year,code,end,early) || (active.year && +active.year!==year) || (active.kind && active.kind!==kind) || !themeMatch(name,active.theme)) return false;
      if(query) {
        const text=((code.endsWith("000") ? data.councils[code]+"議会" : regions[code.slice(0,2)]+data.councils[code])+no+name).normalize("NFKC").replace(/\s/g,"");
        if(!terms.every(t=>text.includes(t)))return false;
      }
      return !active.type || billType(name)===active.type;
    });
  },[data,valid,end,early,active,query]);
  return (
    <Frame>
      <Finder councils={councils} />
      <div className="jump"><a href="#national">全国の議案を種類別に探す ↓</a></div>
      <NationalTopics councils={councils} resource={resource} />
      <Petitions theme={filters.theme}/>
      <Comparison councils={councils} />
      <div className="bar">
        <h2>都道府県を選ぶ <small>{Object.keys(regions).length}都道府県・{total - Object.keys(regions).length}市区町村（全{total}議会）</small></h2>
      </div>
      {areas.map(({ name, items }) => (
        <section key={name}>
          <h3>{name}</h3>
          <nav className="prefectures" aria-label={name}>
            {items.map(({ id, count }) => (
              <Link key={id} href={"/" + id + "/"} prefetch={false}>
                <small>{id}</small>
                <strong>{regions[id]}</strong>
                <span>{count}市区町村</span>
                <b aria-hidden="true">→</b>
              </Link>
            ))}
          </nav>
        </section>
      ))}
      <p className="notice">各都道府県のページから都道府県議会と市区町村議会を選べます。東京都の特別区は区ごとに、政令指定都市の行政区は市ごとに掲載しています。</p>
      <h2 id="national">全地域の議案名をまとめて検索</h2>
      <p className="notice">都道府県名・自治体名・議案名を空白で区切って検索できます。直近5年の収録分が対象です。議案名の候補も含みます。年は資料の掲載年・会期に基づき、提出年と異なる場合があります。未収録の自治体は各ページの「議案名検索」から公式サイトを外部検索できます。</p>
      <p className="type-help">議案の種類は件名からの推定です。「その他」には種類を絞れない件名も含みます。審議状況は資料掲載時点の情報です。</p>
      <form onSubmit={e=>{e.preventDefault();submit(filters);}}>
        <div className="utilities">
          <select aria-label="地域" value={filters.pref} onChange={e=>edit("pref",e.target.value)}><option value="">全国</option>{Object.keys(regions).sort().map(c=><option key={c} value={c}>{regions[c]}</option>)}</select>
          <select aria-label="年・年度" value={filters.year} onChange={e=>edit("year",e.target.value)}><option value="">直近5年</option>{Array.from({length:early?6:5},(_,i)=><option key={i} value={end-i}>{end-i}年・年度</option>)}</select>
          <TypeSelect value={filters.type} change={v=>edit("type",v)}/>
          <select aria-label="種別" value={filters.kind} onChange={e=>edit("kind",e.target.value)}><option value="">審議状況（すべて）</option>{Object.entries(kindLabel).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select>
          <Theme value={filters.theme} onChange={v=>edit("theme",v)}/>
          <a href="#petitions">住民の声・請願と陳情へ</a>
        </div>
        <div className="bar">
        <input value={filters.q} onChange={e=>edit("q",e.target.value)} name="keyword" type="search" aria-label="全地域の議案名検索" placeholder="例　大田区 補正予算" />
        <button type="submit" disabled={state==="検索中…"}>検索</button>
      </div></form>
      <Actions params={{search:1,...filters}} label={[regions[filters.pref]||"全国",filters.year,kindLabel[filters.kind],filters.type,filters.theme,filters.q].filter(Boolean).join(" ")} />
      <p aria-live="polite">{state || (active && data && (query?"「"+query+"」の":"")+"検索結果　"+hits.length+"件")}</p>
      {!state && scope && <Scope info={scope} year={active.year}/>}
      {!state && scope && !hits.length && <p>収録分に該当する件名はありません。種類や年の条件を広げるか、各議会ページの公式資料をご確認ください。</p>}
      {hits.slice(0,limit).map(([y,c,no,name,id,kind],i) => (
        <div key={i}><a className="record name-hit" href={data.urls[id]}>
          <small><TypeLabel name={name}/> {kindLabel[kind]}　{y}{["13107","13118"].includes(c) ? "年度" : "年"}　{c.endsWith("000") ? data.councils[c]+"議会" : regions[c.slice(0,2)]+" "+data.councils[c]}</small>
          <strong>{no} {name} ↗</strong><Tags name={name}/>
        </a><Actions code={c} source={data.urls[id]} label={data.councils[c]+" "+no+" "+name} params={{view:"names",year:y,target:JSON.stringify([data.urls[id],no,name])}}/></div>
      ))}
      {hits.length>limit && <button className="more" onClick={()=>expand(limit+20)}>さらに表示</button>}
      <OtherSites areas={areas} />
    </Frame>
  );
}
