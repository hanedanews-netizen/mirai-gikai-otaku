import {Comparison} from "./insights/Statistics";
import { NationalTopics } from "./Topics";
import OtherSites from "./OtherSites";
import { useState } from "react";
import Link from "next/link";
import Frame from "./frame";
function Coverage({ item }) {
  const years = item.coverage;
  const indexed = years.filter(([,count])=>count);
  const total = indexed.reduce((n,[,count])=>n+count,0);
  return <div className="extent" data-council={item.code} data-count={total}>
    <strong>{total ? "議案名 "+indexed.length+"/6年・"+total.toLocaleString("ja-JP")+"件" : "議案名 未収録"}</strong>
    <div>資料 {years.filter(([, ,has])=>has).length}/6年</div>
    <div>議決結果 {years.reduce((n,y)=>n+y[3],0).toLocaleString("ja-JP")}件</div>
    <div className="periods">{years.map(([year,count,has])=>
      <div key={year} className={count?"indexed":has?"linked":""}>
        {year}{item.fiscal?"年度":""}<br/>{count ? count+"件" : has?"資料":"—"}
      </div>)}</div>
  </div>;
}
export default function Directory({ list, pref, resource }) {
  const [q, set] = useState("");
  const [area, select] = useState(0);
  const areas = pref === "13" ? ["すべて","23区","多摩の市","多摩の町村","島しょ"] : ["すべて","市","町","村"];
  const assembly = list.find(w => w.region === 0);
  const municipalities = list.filter(w => w.region !== 0);
  const filtered = municipalities.filter((w) =>
    (!area || area === w.region) && [w.name, w.code, ...w.aliases.flat()].some(value => value.normalize("NFKC").includes(q.normalize("NFKC").replace(/\s/g, ""))),
  );
  return (
    <Frame pref={pref}>
      <NationalTopics fixedPref={pref} resource={resource} councils={list.map(w=>[w.code,w.name])} />
      <Comparison fixedPref={pref} councils={list.map(w=>[w.code,w.name])}/>
      <h2>直近6年の収録状況</h2>
      <p className="notice">結果0件はサイト内に結果の記録がないことを指します。議案名はサイト内で検索できる候補を含む件数です。「資料」は資料のみ、「—」は未収録です。6年分の表示でも全議案の収録を保証するものではありません。{pref==="13" && "墨田区・荒川区は4月始まりの年度単位です。"}</p>
      {(!q.trim() || [assembly.name+"議会", assembly.code].some(s => s.includes(q.normalize("NFKC").trim()))) && <section>
        <h2>都道府県議会</h2>
        <div className="assembly">
          <Link href={"/" + assembly.code + "/"} prefetch={false}>
            <small>{assembly.code}</small>
            {assembly.name}議会
            <em>{assembly.label}</em>
            <span>→</span>
            <Coverage item={assembly} />
          </Link>
        </div>
      </section>}
      <div className="bar">
        <h2>
          市区町村を選ぶ <small>{filtered.length} / {municipalities.length}</small>
        </h2>
        <input
          type="search"
          aria-label="自治体を検索"
          placeholder="市区町村名・自治体コードで検索"
          value={q}
          onChange={(e) => set(e.target.value)}
        />
      </div>
      <nav aria-label="地域">
        {areas.map((label,i) => (!i || list.some(w => w.region === i)) && <button key={label} aria-pressed={area === i} onClick={() => select(i)}>{label}</button>)}
      </nav>
      {list.some(w => w.aliases.length) && <p className="notice">行政区名や区コードでも検索できます。議案は市議会のページに掲載しています。</p>}
      {areas.map((label,i) => {
        const group = filtered.filter(w => w.region === i);
        return group.length ? <section key={label}>
        <h2>{label} <small>{group.length}</small></h2>
        <div className="grid">
        {group.map((w) => (
          <Link key={w.code} href={"/" + w.code + "/"} prefetch={false}>
            <small>{w.code}</small>
            {w.name}
            <em>{w.label}</em>
            <span>→</span>
            <Coverage item={w} />
          </Link>
        ))}
      </div>
      </section> : null;
      })}
      {!filtered.length && <p>該当する市区町村がありません。</p>}
      <OtherSites pref={pref} />
    </Frame>
  );
}
