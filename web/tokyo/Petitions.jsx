import {useEffect,useState} from "react";
import {themeMatch} from "./tools";

const norm = s=>String(s).normalize("NFKC").toLowerCase().replace(/\s/g,"");
function Item({r}) {
  const [code,org,year,kind,num,title,date,decision,committee,result,status,fields,summary,db,source,original]=r;
  return <article>
    <small><a href={"/gikai/"+code+"/#petitions"}>{org}議会</a>　{year}年　{kind} {num}　<strong>{status==="結果記載なし"?status:result}</strong></small>
    <h3>{title}</h3>
    <p>会議録の照合状況　{r[17] || r[16]}</p>
    <p>受付日 {date||"記載なし"}　議決日 {decision||"記載なし"}　審査委員会 {committee||"記載なし"}</p>
    <p>生活分野（自動分類）　{fields.join(" ／ ")}</p>
    {summary && <p>みらい議会の説明（件名から自動生成）　{summary}</p>}
    <a href={db}>請願DBで{r[16]==="一括審査"?"一括審査の記録を確認":r[16]==="発言確認"?"会議録を確認":"詳細を見る"} ↗</a>　<a href={source}>議会の出典 ↗</a>　{original && <a href={original}>原文 ↗</a>}
  </article>;
}
export default function Petitions({code,preview,theme}) {
  const [open,set]=useState(false),[data,load]=useState(null),[error,fail]=useState(false);
  const [q,query]=useState(""),[filters,filter]=useState({}),[limit,more]=useState(20);
  useEffect(()=>{
    function jump(){
      if(location.hash==="#petitions"){
        if(!code)set(true);
        requestAnimationFrame(()=>document.getElementById("petitions")?.scrollIntoView());
      }
    }
    jump();window.addEventListener("hashchange",jump);
    return ()=>window.removeEventListener("hashchange",jump);
  },[code]);
  useEffect(()=>{
    if (!open || data) return;
    const ac=new AbortController();
    fail(false);
    (code ? Promise.all(preview.years.map(y=>fetch("/gikai/petitions/"+code+"/"+y+".json",{signal:ac.signal,cache:"no-cache"}).then(r=>r.json()))).then(groups=>({rows:groups.reverse().flat()})) : fetch("/gikai/petitions.json",{signal:ac.signal,cache:"no-cache"}).then(r=>r.json())).then(d=>{
      if(!Array.isArray(d.rows)) throw Error();
      load(d.rows.filter(r=>!code || r[0]===code));
    }).catch(()=>{if(!ac.signal.aborted)fail(true)});
    return ()=>ac.abort();
  },[open,code,data,preview]);
  const list=data||[];
  const rows=list.filter(r=>Object.entries(filters).every(([i,v])=>!v||[r[i]].flat().includes(v)) &&
    (!theme || themeMatch(r[5],theme)) && norm([r[1],r[4],r[5],r[8]].join(" ")).includes(norm(q)));
  return <section className="voices" id="petitions">
    <h2>住民の声・請願と陳情</h2>
    <p>「請願DBは基本情報のみ」は、公開索引に発言データが登録されていない状態です。議会での審議の有無は判断できません。会議録は請願DBが自動収集・整理しているため、一部の記録に抜けや誤りがある場合があります。随時追加・修正されています。最新の内容はリンク先でご確認ください。</p>
    <p>情報提供 <a href="https://seigandb.github.io/">請願DB</a>（基本情報を転載）　採択は行政による実施を意味しません。結果の記載がない場合、審査状況は不明です。</p>
    {code && !preview.count ? <p>この議会は請願DBの掲載データがありません。請願・陳情の有無は確認できません。</p> : <>
    {code && !open && <><p>最新の{preview.latest.length}件 ／ 全{preview.count}件（受付日順、日付不明は収録年で表示）</p>
      {preview.latest.map(r=><Item key={r[13]} r={r}/>)}</>}
    {code && <div className="archive-call">
      <a href={"/gikai/petitions/"+code+"/"}>すべての請願・陳情を見る（全{preview.count}件）</a>
      <p>{preview.years[0]}〜{preview.years.at(-1)}年のうち{preview.years.length}年分　請願 {preview.kinds[0]}件 ／ 陳情 {preview.kinds[1]}件 ／ 要望書 {preview.kinds[2]}件</p>
    </div>}
    <button type="button" aria-expanded={open} onClick={()=>set(!open)}>{open?"一覧を閉じる":(code?"この議会":"全国")+"の請願・陳情・要望書を検索"}</button>
    {open && (error?<p role="alert">取得できませんでした。一覧を閉じて再度お試しください。</p>:!data?<p>読み込み中…</p>:<>
      <div className="voicefilters">
        <input type="search" aria-label="請願の検索" placeholder="議会名・件名・受付番号・委員会" value={q} onChange={e=>{query(e.target.value);more(20)}}/>
        {[[1,"議会"],[3,"区分"],[2,"収録年"],[10,"審査結果"],[11,"生活分野"],[17,"会議録の照合状況"]].map(([i,label])=>code&&i===1?null:
          <select key={i} aria-label={"請願の"+label} value={filters[i]||""} onChange={e=>{filter({...filters,[i]:e.target.value});more(20)}}>
            <option value="">{label}すべて</option>
            {[...new Set(list.flatMap(r=>r[i]))].sort().map(v=><option key={v}>{v}</option>)}
          </select>)}
      </div>
      {theme && <p>議案検索の暮らしのテーマ「{theme}」を適用中</p>}
      <p role="status">{rows.length}件 ／ 収録{list.length}件</p>
      {rows.slice(0,limit).map(r=><Item key={r[13]} r={r}/>)}
      {rows.length>limit && <button type="button" onClick={()=>more(limit+20)}>さらに20件表示</button>}
    </>)}</>}
    {code && <p><a href="/gikai/#petitions">全国の請願・陳情を検索 →</a></p>}
  </section>;
}
