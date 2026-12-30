import {useEffect,useState} from "react";
import {useRouter} from "next/router";
import regions from "../regions.json";

const nf=new Intl.NumberFormat("ja-JP");
const fmt=n=>nf.format(n);
const cats=["総人口","0〜14歳","75歳以上"];
const names=["total","young","older"];
const dates=["2020年 基準","2040年 推計","2050年 推計"];
const normalize=s=>s.normalize("NFKC").replace(/ケ/g,"ヶ").replace(/梼/g,"檮").replace(/\s+/g,"");
const display=(c,n)=>c.endsWith("000")?n+"議会":regions[c.slice(0,2)]+" "+n;
const yen=n=>n===null?"対象外":fmt(n)+"円";

function useFigures() {
  const [open,set]=useState(false);
  useEffect(()=>{
    function reveal() {
      if(location.hash!=="#insights")return;
      set(true);
      requestAnimationFrame(()=>document.getElementById("insights")?.scrollIntoView());
    }
    reveal();window.addEventListener("hashchange",reveal);
    return ()=>window.removeEventListener("hashchange",reveal);
  },[]);
  return {open,onToggle:e=>set(e.currentTarget.open)};
}

function Money({code,gift:g,refs:r}) {
  const ratio=g.received>0?(100*g.cost/g.received).toFixed(1)+"％":"算出せず（受入額0円）";
  return <section aria-label="ふるさと納税の内訳">
    <h3>ふるさと納税　寄付と経費</h3>
    <div className="fund-grid">
      <div>
        <h4>2025年度　受入額 <small>決算見込</small></h4>
        <strong data-amount="received">{yen(g.received)}</strong>
        {g.proxy>0 && <p>うち被災自治体の代理受入額 <b data-amount="proxy">{yen(g.proxy)}</b></p>}
        {code==="13000" && <p>2025年度の指定では東京都は申出をしておらず、都への寄付は特例控除の対象外です。</p>}
      </div>
      <div>
        <h4>2025年度　募集費用 <small>決算見込</small></h4>
        <strong data-amount="cost">{yen(g.cost)}</strong>
        <p>うちポータル事業者への支払額 <b data-amount="portal">{yen(g.portal)}</b></p>
        <p>受入額に対する割合　<b data-ratio="cost">{ratio}</b></p>
      </div>
    </div>
    <p className="stat-note">ポータル事業者への支払額は募集費用に含みます。費用の割合は年度の単純比率です。指定制度の対象期間とは異なるため、制度の基準に適合するかは判定できません。</p>
    <div className="tax-year">
      <span>2026年度課税分　市町村民税の控除額{g.deduction!==null?"（推計を含む）":""}</span>
      <strong data-amount="deduction">{g.deduction===null?"都道府県は集計対象外":yen(g.deduction)}</strong>
    </div>
    <p className="stat-note">控除額は2026年6月1日時点の集計で、住民の寄付によって軽減される税額です。受入額とは期間も制度も異なり、差額から自治体の損益は分かりません。金額は円単位に四捨五入しています。</p>
    <div className="guide-links">
      <a href={r.donationIndex}>総務省「現況調査」</a>
      <a href={r.receipt}>受入額 E{g.row}・費用 R{g.row}・ポータル Y{g.row}{g.proxy>0?"・代理 K"+g.row:""}（Excel）</a>
      {g.taxRow!==null&&<a href={r.tax}>控除額 BE{g.taxRow}（Excel）</a>}
      <span>取得 {r.donationDate}{g.taxRow!==null&&r.taxDate!==r.donationDate?" ／ 控除 "+r.taxDate:""}</span>
    </div>
  </section>;
}

function People({population:p,joint,refs:r}) {
  return <section aria-label="人口の見通し" className="forecast" data-region={joint?"joint":"local"}>
    <h3>{joint?"福島県浜通り地域の人口推計":"将来の人口はどう変わるか"}</h3>
    {joint&&<p className="joint-warning"><b>13市町村を合わせた地域の値です。</b> 社人研の2023年推計には、この市町村単独の値はありません。以下の人数を各自治体に配分していません。</p>}
    <p className="stat-note">国立社会保障・人口問題研究所の2023年推計です。2020年を基準に、各区分の人数を比べます。棒の長さは区分ごとの最大値を100としたものです。</p>
    {names.map((key,i)=>{
      const a=p[key],delta=a[2]-a[0],max=Math.max(1,...a);
      return <div key={key} className="population-line" data-series={key}>
        <h4>{cats[i]}<span>2050年までに {delta===0?"増減なし":fmt(Math.abs(delta))+(delta>0?"人増":"人減")}</span></h4>
        <div>{a.map((n,j)=><div className="population-year" key={j}>
          <small>{dates[j]}</small><b>{fmt(n)}人</b>
          <div aria-hidden="true"><i style={{width:(100*n/max)+"%"}}/></div>
        </div>)}</div>
      </div>;
    })}
    <p className="stat-note">推計は一定の仮定に基づきます。学校の在籍見込みや施設の必要数は、個別の計画や利用実績もご確認ください。</p>
    <div className="guide-links">
      <a href={r.projectionIndex}>社人研「日本の地域別将来推計人口」</a>
      {r.projectionLinks.map((url,i)=><a href={url} key={url}>{cats[i]} E{p.row}・I{p.row}・K{p.row}（Excel）</a>)}
      <span>取得 {r.projectionDate}</span>
    </div>
  </section>;
}

export function LocalFigures({code,figures}) {
  const disclosure=useFigures();
  return <details {...disclosure} id="insights" className="stat-sheet">
    <summary>ふるさと納税と将来人口 <span>総務省・社人研の原表を見る</span></summary>
    <Money code={code} {...figures}/><People {...figures}/>
  </details>;
}

function ComparisonValues({mode,item}) {
  if(mode&&!item.people)return <span className="stat-note">個別推計なし　浜通り地域の値は自治体ページに掲載</span>;
  const labels=mode?dates:["2025年度 受入額","2025年度 募集費用","2026年度課税 控除額"];
  const values=mode?item.people[mode-1].map(n=>fmt(n)+"人"):[item.received,item.cost,item.deduction].map(yen);
  return <div className="compare-values">{values.map((v,i)=><div key={i}><small>{labels[i]}</small><b>{v}</b></div>)}</div>;
}

export function Comparison({councils,fixedPref=""}) {
  const disclosure=useFigures(),{basePath}=useRouter();
  const [table,load]=useState(null),[failed,error]=useState(false),[attempt,retry]=useState(0);
  const [mode,choose]=useState(0),[pref,select]=useState(fixedPref),[q,query]=useState("");
  const [kept,keep]=useState([]),[limit,expand]=useState(12);
  useEffect(()=>{
    if(!disclosure.open||table)return;
    const ctrl=new AbortController();
    error(false);
    fetch(basePath+"/insights.json",{signal:ctrl.signal}).then(res=>{
      if(!res.ok)throw Error();
      return res.json();
    }).then(({comparison,version})=>{
      if(version!==1 || councils.some(([c])=>!comparison[c]))throw Error();
      if(!ctrl.signal.aborted)load(comparison);
    }).catch(()=>{if(!ctrl.signal.aborted)error(true);});
    return ()=>ctrl.abort();
  },[disclosure.open,basePath,table,attempt]);
  const filtered=disclosure.open?councils.filter(([c,n])=>c.startsWith(pref)&&normalize(display(c,n)+c).includes(normalize(q))):[];
  const pinned=councils.filter(([code])=>kept.includes(code));
  const row=([code,name],saved=false)=><div key={code} className="compare-row" data-match={code}>
    <a href={basePath+"/"+code+"/#insights"}>{display(code,name)} ↗
      {!mode&&code==="13000"&&<small className="scope-caution">2025年度は特例控除の対象外</small>}
      {!mode&&table[code].proxy>0&&<small className="scope-caution">うち代理受入 {yen(table[code].proxy)}</small>}
    </a>
    <ComparisonValues mode={mode} item={table[code]}/>
    <button type="button" aria-label={display(code,name)+(saved?"を比較から外す":"を比較に追加")} disabled={!saved&&(kept.includes(code)||kept.length>=4)}
      onClick={()=>keep(saved?kept.filter(c=>c!==code):[...kept,code])}>
      {saved?"外す":kept.includes(code)?"選択済み":"比較に追加"}
    </button>
  </div>;
  return <details {...disclosure} id="insights" className="stat-sheet">
    <summary>ふるさと納税と将来人口を比べる <span>最大4団体を並べて比較</span></summary>
    <p>都道府県や市区町村を選ぶと、調べたい地域を並べて確認できます。団体名から原典と詳しい内訳を開けます。</p>
    <div className="utilities stat-switch" aria-label="比較する指標">{["ふるさと納税",...cats].map((v,i)=>
      <button key={v} type="button" aria-pressed={i===mode} onClick={()=>choose(i)}>{v}</button>
    )}</div>
    <p className="stat-note">{mode?"社人研の2023年推計。2020年は基準人口、2040・2050年は推計です。福島県浜通りの13市町村は個別推計がありません。":"総務省の現況調査。受入・費用は決算見込、控除は市町村民税のみで推計を含みます。受入に被災自治体の代理分が含まれる場合があります。期間・対象が異なるため、差し引いて損益を示すことはできません。"}</p>
    {disclosure.open&&(failed?<p role="alert">比較表を読み込めませんでした。<button type="button" onClick={()=>retry(attempt+1)}>再読み込み</button></p>:!table?<p role="status">比較表を読み込み中…</p>:<>
      {pinned.length>0 && <div className="chosen"><h3>比較中　{pinned.length} / 4団体</h3>{pinned.map(v=>row(v,true))}</div>}
      <div className="stat-fields">
        {!fixedPref&&<label>都道府県<select value={pref} onChange={e=>{select(e.target.value);expand(12);}}>
          <option value="">全国</option>{Object.keys(regions).sort().map(c=><option value={c} key={c}>{regions[c]}</option>)}
        </select></label>}
        <label>団体名・コード<input type="search" value={q} onChange={e=>{query(e.target.value);expand(12);}} placeholder="例　大田区、13111"/></label>
      </div>
      <p role="status">{fmt(filtered.length)}団体　{filtered.length===0&&"検索条件を変えてください。"}</p>
      {filtered.slice(0,limit).map(v=>row(v))}
      {filtered.length>limit&&<button type="button" onClick={()=>expand(limit+20)}>さらに20団体を表示</button>}
    </>)}
    <noscript>比較にはJavaScriptが必要です。各自治体ページで原典と数値を確認できます。</noscript>
  </details>;
}
