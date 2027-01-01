import {types,billType} from "./classify/types.mjs";
import {yearRows,pathsToRecords} from "./coverage.mjs";
export function TypeSelect({value,change}) {
  return <select aria-label="議案の種類" value={value} onChange={e=>change(e.target.value)}>
    <option value="">議案の種類（すべて）</option>
    {types.map(t=><option key={t} value={t}>{t}</option>)}
  </select>;
}
export const parseType = s=>types.includes(s)?s:"";
export function TypeLabel({name}) {
  return <span className="bill-type">{billType(name)}</span>;
}
export function Scope({info,year}) {
  return <p className="scope-line" data-size={info.count} data-titles={info.titles} data-results={info.decisions}>
    <b>{year?year+"年・年度":"直近6年"}の検索範囲</b>
    <span>対象 {info.count.toLocaleString("ja-JP")}議会</span>
    <span>議案名あり {info.titles.toLocaleString("ja-JP")}</span>
    <span>結果あり {info.decisions.toLocaleString("ja-JP")}</span>
    <span>議案名未収録 {(info.count-info.titles).toLocaleString("ja-JP")}</span>
    <small>地域と期間内で1件以上を収録した議会数です。検索語や議案の種類で絞り込む前の範囲を示します。{info.excluded>0&&" 墨田区・荒川区は年度単位です。直近6年の範囲外となる"+info.excluded.toLocaleString("ja-JP")+"議会は対象から除いています。"}</small>
  </p>;
}
export function Coverage({ward,titles,recentYears,suffix,extra}) {
  const rows=yearRows(recentYears,titles,ward.sources);
  const guides=pathsToRecords(ward,extra);
  return <details className="coverage" id="coverage">
    <summary>収録状況　議案名 {rows.filter(r=>r.titles).length}/{rows.length}{suffix}　議決結果 {rows.filter(r=>r.decisions).length}/{rows.length}{suffix}</summary>
    <p>直近6年でこのサイトに収録した範囲です。未収録でも議会で扱われた可能性があります。日付は登録資料のうち最も新しい確認日です。</p>
    <ul className="year-scope">{rows.map(r=><li key={r.year} data-year={r.year} data-docs={r.docs} data-names={r.titles} data-results={r.decisions}>
      <strong>{r.year}{suffix}</strong>
      <span>{r.docs?"資料 "+r.docs+"件":"資料未収録"}</span>
      <span>{r.titles?"議案名 "+r.titles+"件":"議案名未収録"}</span>
      <span>{r.decisions?"議決結果 "+r.decisions+"件":"結果未収録"}</span>
      <span>{r.checked?"確認 "+r.checked:"確認日不明"}</span>
    </li>)}</ul>
    <p>議案名には候補を含みます。議決結果は採否等を記録した件数です。出席者ごとの賛否や、全議案の収録を保証するものではありません。</p>
    <b>議会が案内する資料の入口</b>
    <div className="guide-links"><a href={ward.url}>公式サイト ↗</a>{guides.map(g=><a key={g.url} href={g.url}>{g.title} ↗</a>)}</div>
    <p>リンク先で本会議・委員会の種類と対象年をご確認ください。入口の登録だけでは本文の収録や現在の接続状況は分かりません。</p>
  </details>;
}
