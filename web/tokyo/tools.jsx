import { useEffect, useState } from "react";

import { themes, topicMatch } from "./topic-labels.mjs";
export const topics = {
  子育て: /子育て|児童|保育|こども|子ども|育児/,
  福祉: /福祉|介護|高齢|障害|障がい/,
  防災: /防災|避難|災害|消防|耐震/,
  交通: /道路|交通|バス|鉄道|駐車/,
  教育: /教育|学校|給食|図書館/,
  医療: /医療|病院|保健|診療/,
};
export function themeMatch(name, theme) {
  if (!theme) return true;
  if (themes.includes(theme)) return topicMatch(name,theme);
  if (theme === "未分類") return !themes.some(t=>topicMatch(name,t)) && !Object.values(topics).some(re=>re.test(name));
  return Object.hasOwn(topics,theme) && topics[theme].test(name);
}
export function Theme({value,onChange}) {
  return <select aria-label="暮らしのテーマ" value={value} onChange={e=>onChange(e.target.value)}>
    <option value="">暮らしのテーマ</option>
    {[...themes,...Object.keys(topics),"未分類"].map(k=><option key={k}>{k}</option>)}
  </select>;
}
export function Tags({name}) {
  return <small>{Object.entries(topics).filter(([,re])=>re.test(name)).map(([t,re])=>t+"（"+name.match(re)[0]+"）").join("　")}</small>;
}
const explicit = ["承認","同意","認定","適任","原案同意","原案認定","原案承認","原案可決及び認定","撤回","取下げ","延期","廃案"];
export const kindLabel = {...Object.fromEntries(explicit.map(k=>[k,k])),candidate:"議案名候補", enacted:"可決", rejected:"否決", introduced:"審議中", preparing:"提出予定"};
export function readLink() {
  return Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
}
const key="haneda-gikai-v1";
export function Actions({params,label,source,code}) {
  const [message,setMessage]=useState("");
  const address=()=> (code ? location.origin+"/gikai/"+code+"/" : location.origin+location.pathname)+"#"+new URLSearchParams(params);
  async function copy(report) {
    const text=report ? [label,address(),"原典 "+source,"訂正内容　"].join("\n") : address();
    try { await navigator.clipboard.writeText(text);setMessage(report?"報告用にコピーしました。窓口に貼り付けてください。":"リンクをコピーしました"); }
    catch { window.prompt("コピーしてください",text); }
  }
  function save() {
    try {
      const url=address();
      const list=JSON.parse(localStorage.getItem(key)||"[]").filter(x=>x.url!==url);
      localStorage.setItem(key,JSON.stringify([{label,url},...list].slice(0,30)));
      window.dispatchEvent(new Event(key));setMessage("この端末に保存しました");
    } catch {setMessage("端末に保存できません");}
  }
  return <div className="utilities">
    <button type="button" onClick={()=>copy(false)}>{source?"議案":"検索条件"}の共有</button>
    {source ? <><button type="button" onClick={()=>copy(true)}>誤り報告用にコピー</button>
      <a href="https://money.hanedanews.com/contact/" rel="noreferrer" target="_blank">連絡窓口 ↗</a></> :
      <button type="button" onClick={save}>この端末に保存</button>}
    <small role="status">{message}</small>
  </div>;
}
export function Reading() {
  const [large,toggle]=useState(false), [help,open]=useState(false), [saved,load]=useState([]);
  useEffect(()=>{
    function sync(){try {load(JSON.parse(localStorage.getItem(key)||"[]").filter(x=>new URL(x.url).origin===location.origin));} catch {}}
    sync();window.addEventListener(key,sync);return ()=>window.removeEventListener(key,sync);
  },[]);
  return <div className="reading">
    <div className="utilities">
      <button aria-pressed={large} onClick={()=>{document.documentElement.classList.toggle("large",!large);toggle(!large);}}>文字拡大</button>
      <button aria-expanded={help} onClick={()=>open(!help)}>初めての方・用語集</button>
      {saved.length>0 && <><select aria-label="保存した議会と検索条件" value="" onChange={e=>{if(e.target.value) location.assign(e.target.value);}}>
        <option value="">端末の保存一覧</option>{saved.map(x=><option key={x.url} value={x.url}>{x.label}</option>)}</select>
        <button onClick={()=>{localStorage.removeItem(key);load([]);}}>保存を全削除</button></>}
    </div>
    {help && <div><p>地域を選び、議案の正式名称や資料を検索できます。議案名候補は資料から抽出した名称です。収録範囲は議会ごとに異なります。最新の状況は原典でご確認ください。</p>
      <dl>{[["付託","本会議から委員会に審査を任せること。"],["継続審査","会期が終わっても引き続き審査すること。"],["専決処分","法律の定めにより、議会の議決を経ずに首長が決定すること。"],["可決・否決","議会が議案を認めることを可決、認めないことを否決といいます。"]].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></div>}
  </div>;
}
