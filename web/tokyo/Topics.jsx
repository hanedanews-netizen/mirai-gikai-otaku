import { useEffect, useState } from "react";
import regions from "./regions.json";
import { themes, topicMatch } from "./topic-labels.mjs";

const nf = new Intl.NumberFormat("ja-JP");
const fmt = n => nf.format(n);
const signed = n => (n>0?"+":"") + fmt(n);
const display = (code,name) => code.endsWith("000") ? name+"議会" : regions[code.slice(0,2)]+" "+name;
const placeKey = s => s.normalize("NFKC").replace(/ケ/g,"ヶ").replace(/梼/g,"檮").replace(/\s+/g, "");
function useAnchor() {
  const [open, expand] = useState(false);
  useEffect(() => {
    function restore() {
      if (location.hash !== "#topics") return;
      expand(true);
      requestAnimationFrame(() => document.getElementById("topics")?.scrollIntoView());
    }
    restore();
    window.addEventListener("hashchange",restore);
    return () => window.removeEventListener("hashchange",restore);
  }, []);
  return {open, onToggle:e=>expand(e.currentTarget.open)};
}
function percentage(change,base) {
  const delta=100*Math.abs(change)/base;
  if (change && delta<0.05) return "0.05％未満の"+(change>0?"増":"減");
  return (change>0?"+":change<0?"−":"")+delta.toFixed(1)+"％";
}
function DateLabel({value}) {
  const [year, month, day] = value.split("-");
  return <time dateTime={value}>{year}年{Number(month)}月{day ? Number(day)+"日" : "の会期"}</time>;
}
function Amount({y}) {
  return <section className="budget-year">
    <h4>{y.year}年度</h4>
    <b>{fmt(y.fee)} <span>千円</span></b>
    <p>歳出の {(100*y.fee/y.total).toFixed(3)}％</p>
    <p>歳出総額 {fmt(y.total)} 千円</p>
    {y.population !== null && <p>住民1人当たり {fmt(Math.round(y.fee*1000/y.population))} 円<br />
      翌年1月1日人口 {fmt(y.population)} 人</p>}
    <div className="budget-sources">
      <a href={y.index}>総務省の決算資料</a>
      <a href={y.feeURL}>議会費 {y.feeCell}（Excel）</a>
      <a href={y.totalURL}>歳出 {y.totalCell}（Excel）</a>
      {y.populationCell && <a href={y.populationURL}>人口 {y.populationCell}（Excel）</a>}
      <span>資料取得 {y.retrieved}</span>
    </div>
  </section>;
}

export function CouncilTopics({resource, titles, inPeriod, openNames}) {
  const disclosure = useAnchor();
  const {yearsData:[a,b],records} = resource;
  const change = b.fee-a.fee;
  return <details className="topic-sheet" id="topics" {...disclosure}>
    <summary><span>議会費・公共施設・付帯決議</span>
      <span className="topic-preview">{b.year}年度の議会費 {fmt(b.fee)} 千円</span></summary>
    <h3>議会にいくら使ったか</h3>
    <p className="budget-diff">前年度比 <strong>{signed(change)} 千円</strong>
      {a.fee>0 && "（"+percentage(change,a.fee)+"）"}</p>
    <div className="budget-pair"><Amount y={a}/><Amount y={b}/></div>
    {resource.history.length>0 && <details className="budget-history"><summary>過去の議会費を見る</summary>
      {resource.history.map(y=><Amount y={y} key={y.year}/>)}</details>}
    <p className="topic-note">総務省「地方財政状況調査」の普通会計決算です。議会費には議員報酬や議会事務局の経費などが含まれます。金額の増減理由は自治体の決算説明書でご確認ください。</p>
    <h3>公共施設と付帯決議を探す</h3>
    <div className="topic-filters">
      {themes.map(topic=>{
        const count = titles.filter(t=>inPeriod(t)&&topicMatch(t.name,topic)).length;
        return <a key={topic} href={"#view=names&theme="+encodeURIComponent(topic)}
          onClick={()=>openNames(topic)}>{topic}の議案名　{fmt(count)} 件</a>;
      })}
    </div>
    <p className="topic-note">直近5年の収録名に含まれる語で絞り込みます。件名には未確認の候補も含みます。0件でも、非公表や議案がないことを意味しません。</p>
    <h3>原典で確認した事例</h3>
    <p className="topic-note">付帯決議は、予算や条例などに対して議会が意見や要望を示すものです。本案と付帯決議の採決、委員会と本会議を分けています。可決後の実施状況は別途確認が必要です。</p>
    {records.length===0 && <p>この議会の確認済み事例はまだ掲載していません。</p>}
    {records.map(x=><article key={[x.date,x.kind,x.body,x.number,x.target].join("/")} className="decision">
      <div className="decision-top"><span>{x.kind}　<DateLabel value={x.date}/></span>
        <strong className={x.result==="否決"?"denied":""}>{x.body}・{x.result}</strong></div>
      <h4>{x.number}　{x.target}</h4><p>{x.summary}</p>
      {x.sources.map(s=><a key={s.url+s.locator} href={s.url} target="_blank" rel="noopener noreferrer">{s.locator} ↗</a>)}
    </article>)}
  </details>;
}

export function NationalTopics({councils, resource, fixedPref=""}) {
  const disclosure=useAnchor();
  const [q,query]=useState("");
  const [pref,select]=useState(fixedPref);
  const upstream=fixedPref ? "../" : "./";
  const [kind,choose]=useState("");
  const [limit,expand]=useState(12);
  const {years,amounts,reviewed}=resource;
  const selected=reviewed.filter(x=>!kind||x[1]===kind);
  const included=new Set(selected.map(r=>r[0]));
  const matches=councils.map(([code,name],i)=>({code,name,fees:amounts[i]}))
    .filter(({code,name})=>(!kind||included.has(code))&&code.startsWith(pref)&&
      placeKey(display(code,name)+code).includes(placeKey(q)));
  const update=setter=>event=>{setter(event.target.value);expand(12);};
  return <details className="topic-sheet" id="topics" {...disclosure}>
    <summary>議会費を比べる・公共施設と付帯決議を調べる
      <span className="topic-preview">{fmt(councils.length)} 議会の決算</span></summary>
    <p>自治体ごとに2年分の議会費と、資料で採否を確認した事例を表示します。自治体名から原典を確認できます。</p>
    <div className="topic-controls">
      {!fixedPref && <label>都道府県<select value={pref} onChange={update(select)}>
        <option value="">全国</option>{Object.keys(regions).sort().map(p=><option key={p} value={p}>{regions[p]}</option>)}
      </select></label>}
      <label>自治体名・コード<input value={q} type="search" onChange={update(query)} placeholder={fixedPref ? "市区町村名など" : "例　大田区、09210"}/></label>
      <label>掲載内容<select value={kind} onChange={update(choose)}>
        <option value="">議会費（全議会）</option>
        {themes.map(t=><option key={t} value={t}>{t}の確認済み事例</option>)}
      </select></label>
    </div>
    <p role="status">{fmt(matches.length)} 議会　<span className="topic-note">普通会計決算・単位は千円</span></p>
    {matches.slice(0,limit).map(({code,name,fees:[a,b]})=><article className="topic-row" key={code}>
      <a href={upstream+code+"/#topics"}>{display(code,name)} →</a>
      <div className="topic-amounts">
        <span>{years[0]}年度 <b>{fmt(a)}</b></span>
        <span>{years[1]}年度 <b>{fmt(b)}</b></span>
        <span>増減 <b>{signed(b-a)}</b></span>
      </div>
      {selected.filter(r=>r[0]===code).map(([,k,body,result,date,target],i)=>
        <p key={i}>{k}　<DateLabel value={date}/>　{body}・{result}　{target}</p>)}
    </article>)}
    {limit<matches.length && <input className="topic-more" type="button" onClick={()=>expand(limit+20)} value="さらに20議会を表示"/>}
    {!matches.length && <p>条件に合う収録例がありません。自治体名や掲載内容の条件を変えてください。</p>}
    <p className="topic-note">事例は採否を確認した一部です。網羅状況は議会によって異なります。件名の候補を広く探すには全国検索をご利用ください。</p>
    <div className="topic-filters">{themes.map(t=>
      <a key={t} href={(fixedPref ? upstream : "")+"#search=1&pref="+pref+"&theme="+encodeURIComponent(t)}>{t}を議案名から検索</a>)}</div>
  </details>;
}
