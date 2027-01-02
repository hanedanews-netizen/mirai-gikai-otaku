import Petitions from "../Petitions";
import {petitionPreview} from "../data";
import {TypeSelect,TypeLabel,parseType,Coverage} from "../insights/Search";
import {recentPeriod} from "../insights/coverage.mjs";
import {billType} from "../insights/classify/types.mjs";
import {LocalFigures} from "../insights/Statistics";
import { Actions, Tags, Theme, themeMatch, kindLabel, readLink } from "../tools";
import { useEffect, useMemo, useState } from "react";
import { CouncilTopics } from "../Topics";
import Frame from "../frame";
import { codes, loadWard, directory, nationalResources, councilResources, councilInsights } from "../data";
import regions from "../regions.json";
import Directory from "../directory";
import { searchBills } from "../../src/features/bills/shared/utils/search-bills";
import {
  BILL_STATUS_GROUPS,
  BILL_STATUS_GROUP_LABELS,
  countByStatusGroup,
  filterByStatusGroup,
  toBillStatusGroup,
} from "../../src/features/bills/shared/utils/bill-status-group";
export function getStaticPaths() {
  return {
    paths: [...Object.keys(regions), ...codes()].map((code) => ({ params: { code } })),
    fallback: false,
  };
}
export function getStaticProps({ params }) {
  if (regions[params.code]) {
    const list = directory(params.code);
    return {props: {pref: params.code, list, resource: nationalResources(list.map(w => w.code))}};
  }
  const { bills, titleIndex = [], ...ward } = loadWard(params.code);
  const refs = new Map(ward.sources.map((s, i) => [s.url, i]));
  const names = titleIndex.map(b => [refs.get(b.source), b.number, b.name]);
  const entries = bills.map((b) => [
    refs.get(b.source),
    b.number,
    b.name,
    b.result,
    b.tags[0]?.label || "",
    b.status,
    b.evidence || "",
    b.verified || "",
  ]);
  const fiscal = ["13107", "13118"].includes(ward.code);
  const jst = new Date(Date.now() + 9 * 3600000);
  const endYear = jst.getUTCFullYear() - Number(fiscal && jst.getUTCMonth() < 3);
  return { props: { preview:petitionPreview(ward.code), ward, entries, names, endYear, fiscal, figures:councilInsights(ward.code), resource:councilResources(ward.code) } };
}
const labels = {
  ...BILL_STATUS_GROUP_LABELS,
  enacted: "可決",
  waiting: "提出予定",
};
export default function Page(props) {
  return props.pref ? <Directory key={props.pref} {...props} /> : <Council key={props.ward.code} {...props} />;
}
function Council({ preview, figures, resource, ward, entries, names, endYear, fiscal }) {
  const records = useMemo(
    () =>
      entries.map(
        ([id, number, name, result, label, status, evidence, verified]) => {
          const source = ward.sources[id];
          return {
            year: source.year,
            session: source.title,
            number,
            name,
            result,
            status,
            evidence,
            verified,
            source: source.url,
            tags: label ? [{ label }] : [],
          };
        },
      ),
    [ward, entries],
  );
  const titles = useMemo(() => [...entries, ...names]
    .sort((a,b) => a[0]-b[0])
    .map(([id, number, name,, ,status]) => ({...ward.sources[id], number, name,status:status||"candidate"})), [entries, names, ward]);
  const [q, set] = useState("");
  const [group, select] = useState("all");
  const recentYears = recentPeriod(endYear);
  const available = new Set(ward.sources.map(s => s.year));
  const years = [...new Set([...recentYears, ...available])].sort((a,b) => b-a);
  const suffix = fiscal ? "年度" : "年";
  const [year, choose] = useState(0);
  const [limit, expand] = useState(20);
  const inYear = (x) => year ? x.year === year : recentYears.includes(x.year);
  const docs = ward.sources.filter(inYear);
  const latest = ward.sources.find(s => recentYears.includes(s.year));
  const defaultView = records.some(b => b.year === latest?.year) ? "bills" : "sources";
  const [view, show] = useState(defaultView);
  const [type, setType]=useState("");
  const [theme, pick] = useState("");
  const [target, focus] = useState("");
  useEffect(()=>{
    function restore(){
      const x=readLink();
      if(location.hash==="#coverage"){
        const sheet=document.getElementById("coverage");
        if(sheet){sheet.open=true;sheet.scrollIntoView();}
      }
      if(!x.view)return;
      setType(parseType(x.type));
      if(["names","sources","bills"].includes(x.view)) show(x.view);
      set(x.q||"");choose(years.includes(+x.year)?+x.year:0);
      select(BILL_STATUS_GROUPS.includes(x.group)?x.group:"all");
      pick(x.theme||"");focus(x.target||"");expand(20);
    }
    restore();window.addEventListener("hashchange",restore);
    return ()=>window.removeEventListener("hashchange",restore);
  },[]);
  const bills = view === "bills";
  const searching = view === "names";
  const words = q.normalize("NFKC").trim().split(/\s+/);
  const matches = searching ? titles.filter(t => inYear(t) && (!type || billType(t.name)===type) && themeMatch(t.name,theme) && (!target || target===JSON.stringify([t.url,t.number,t.name])) &&
    words.every(w => (t.number+t.name).normalize("NFKC").replace(/\s/g,"").includes(w))) : [];
  const query = ["site:"+new URL(ward.url).hostname, ward.name, "議案", year ? "令和"+(year-2018)+suffix : "", q].join(" ");
  const covered = new Set((bills ? records : searching ? titles : ward.sources).map(x => x.year));
  const gaps = recentYears.filter(y => !covered.has(y));
  const active = group === "deliberating" || group === "waiting";
  const inProgress = records.filter((b) =>
    ["introduced", "preparing"].includes(b.status),
  );
  const found = searchBills(active ? inProgress : records.filter(inYear), q);
  const counts = countByStatusGroup(found);
  const results = filterByStatusGroup(group==="waiting"?found.filter(b=>b.status==="preparing"):found, group);
  const sources = docs.filter((s) =>
    (s.title + s.topics).normalize("NFKC").includes(q.normalize("NFKC").trim()),
  );
  function reset() {
    focus("");pick("");setType("");
    select("all");
    expand(20);
    set("");
  }
  function pending(k) {
    reset();
    select(k);
    show("bills");
  }
  return (
    <Frame ward={ward}>
      <CouncilTopics resource={resource} titles={titles}
        inPeriod={t => recentYears.includes(t.year)}
        openNames={topic=>{
          reset(); choose(0); show("names"); pick(topic);
          requestAnimationFrame(()=>document.getElementById("record-search")?.scrollIntoView());
        }}/>
      <LocalFigures code={ward.code} figures={figures}/>
      <Petitions code={ward.code} preview={preview} theme={theme}/>
      <div className="bar" id="record-search">
        <h2>{ward.name}議会</h2>
        <nav aria-label="表示内容">
          {records.length > 0 && (
            <button
              type="button"
              aria-pressed={bills}
              onClick={() => {
                if (!records.some(inYear)) choose(records.some(b => recentYears.includes(b.year)) ? 0 : records[0].year);
                show("bills");
                reset();
              }}
            >
              議案一覧
            </button>
          )}
          <button
            type="button"
            aria-pressed={searching}
            onClick={() => { focus(""); show("names"); select("all"); expand(20); }}
          >
            議案名検索
          </button>
          <button
            type="button"
            aria-pressed={view === "sources"}
            onClick={() => {
              show("sources");
              reset();
            }}
          >
            議会資料
          </button>
        </nav>
      </div>
      <div className="utilities" aria-label="収録内容">
        {titles.length>0 && <small>議案名 {titles.length}件</small>}
        {records.some(r=>!["introduced","preparing"].includes(r.status)) && <small>議決結果あり</small>}
        {ward.sources.some(s=>/\.pdf(?:$|[?#])/i.test(s.url)) && <small>PDF資料あり</small>}
      </div>
      <Coverage ward={ward} titles={titles} recentYears={recentYears} suffix={suffix} extra={figures.extra}/>
      <nav aria-label="最新の状況" className="current">
        <button
          type="button"
          aria-pressed={!active && !year}
          onClick={() => {
            reset();
            show(defaultView);
            choose(0);
          }}
        >
          最新順
        </button>
        {["deliberating", "waiting"].filter(k=>countByStatusGroup(inProgress)[k]>0).map((k) => (
          <button
            type="button"
            key={k}
            aria-pressed={group === k}
            onClick={() => pending(k)}
          >
            {labels[k]} {countByStatusGroup(inProgress)[k]}
          </button>
        ))}
      </nav>
      {!active && (
        <nav aria-label="対象年" className="years">
          {[0, ...years].map((y) => (
            <button
              key={y}
              type="button"
              aria-pressed={year === y}
              disabled={!searching && y !== 0 && !available.has(y)}
              title={y && !available.has(y) ? "資料未収録" : undefined}
              onClick={() => {
                if (bills && !records.some(b => y ? b.year === y : recentYears.includes(b.year))) show("sources");
                focus("");choose(y);
                reset();
              }}
            >
              {y ? y + suffix : "直近6年分"}
            </button>
          ))}
        </nav>
      )}
      <p className="notice">
        {!active && !year && (
          <>
            <strong>{recentYears.at(-1)}〜{endYear}{suffix}の収録分を新しい順に表示</strong>
            <br />
            {available.size > 0 && gaps.length > 0 && (
              <>{searching ? "議案名未収録" : bills ? "議案単位で未収録" : "資料未収録"}　{gaps.join("・")}{suffix}。{bills && "「議会資料」もご確認ください。"}<br /></>
            )}
          </>
        )}
        {!available.size ? "年別の議会資料は未収録です。公式サイトをご確認ください。" : active
          ? "公式資料で状況を確認できた議案を、会期をまたいで表示します。"
          : "件数は収録分です。議案ごとの掲載がない会期もあります。PDFなどのリンクは各議会の掲載情報に基づきます。"}
        {ward.pdfFocus && " 議案一覧はPDFから確認できた一部です。全体は「議会資料」でご覧ください。"}
        {ward.checked && (
          <>
            <br />
            公式サイト巡回日　{ward.checked}
          </>
        )}
      </p>
      {bills && !active && docs.length > 0 && (
        <a className="record" href={docs[0].url}>
          <small>{docs[0].year}{suffix}　選択した期間の最新資料</small>
          <strong>{docs[0].title} ↗</strong>
        </a>
      )}
      {!active && ward.guides?.length > 0 && (
        <section>
          <h2>公式サイトの資料案内</h2>
          {ward.guides.map(g => <a key={g.url} className={available.size ? "notice guide" : "record"} href={g.url}>{g.title} ↗</a>)}
        </section>
      )}
      <div className="bar">
        <h2>
          {searching ? "議案名" : bills ? "議案" : "資料"}{" "}
          <small>{searching ? matches.length : bills ? results.length : sources.length}件</small>
        </h2>
        <input
          type="search"
          aria-label="検索"
          placeholder={
            searching ? "議案名・番号で検索" : bills ? "議案名・委員会で検索" : "会期・資料のキーワードで検索"
          }
          value={q}
          onChange={(e) => {
            focus("");set(e.target.value);
            expand(20);
          }}
        />
      </div>
      <Actions params={{view,year,group,q,theme,target,type}} label={[ward.name,year||"直近6年",q,theme,type,labels[group]].filter(Boolean).join(" ")} />
      {searching && titles.length>0 && <div className="utilities">
        <TypeSelect value={type} change={v=>{focus("");setType(v);expand(20);}}/>
        <Theme value={theme} onChange={v=>{focus("");pick(v);expand(20);}}/>
          <a href="#petitions">住民の声・請願と陳情へ</a>
        {target && <button onClick={()=>focus("")}>共有した議案の絞り込みを解除</button>}
      </div>}
      {ward.changes?.length>0 && <section><h3>更新履歴</h3>
        {ward.changes.slice(0,5).map((x,i)=><p key={i}>{x.date}　{x.type}　<a href={x.url}>{x.title} ↗</a></p>)}
        <a href={"/gikai/"+ward.code+"/feed.xml"}>この議会の更新を購読（Atom）</a></section>}
      {bills && !active && (
        <nav aria-label="審議状況">
          {BILL_STATUS_GROUPS.filter(
            (k) => !["deliberating", "waiting"].includes(k),
          ).map((k) => (
            <button
              type="button"
              key={k}
              aria-pressed={group === k}
              onClick={() => {
                select(k);
                expand(20);
              }}
            >
              {labels[k]} {counts[k]}
            </button>
          ))}
        </nav>
      )}
      {bills &&
        results.slice(0, limit).map((b, i) => (
          <details key={[year, group, q, i].join("/")}>
            <summary>
              <small>
                {b.year}{suffix}　{b.session}　{kindLabel[b.status]||labels[toBillStatusGroup(b.status)]}
              </small>
              <br />
              {b.number} {b.name}
            </summary>
            <p>
              {b.result}　{b.tags.map((t) => t.label).join("・")}
            </p>
            {b.evidence && (
              <p>
                <a href={b.evidence}>審議状況の出典（{b.verified}確認）↗</a>
              </p>
            )}
            <a href={b.source}>議会の原資料を見る ↗</a>
            <Actions label={ward.name+" "+b.number+" "+b.name} source={b.source} params={{view:"names",year:b.year,target:JSON.stringify([b.source,b.number,b.name])}}/>
          </details>
        ))}
      {bills && results.length > limit && (
        <button
          type="button"
          className="more"
          onClick={() => expand(limit + 20)}
        >
          さらに表示
        </button>
      )}
      {searching && (
        <>
          <p className="notice">
            {titles.length ? "種類は件名からの推定です。「その他」には種類を絞れない件名も含みます。公式資料本文から抽出した候補も検索します。審議状況は資料掲載時点の情報です。年は資料の掲載年・会期に基づきます。提出・採決の有無は原資料でご確認ください。" : "サイト内の議案名は未収録です。キーワードを入力して外部検索をご利用ください。"}
            <br />
            <a className="external" href={"https://www.google.com/search?q="+encodeURIComponent(query)} target="_blank" rel="noreferrer">
              {ward.name}公式サイトをGoogleで検索 ↗
            </a>（クリック時に検索語を送信）
          </p>
          {matches.slice(0,limit).map((t,i) => (
            <div key={i}><a className="record name-hit" href={t.url}>
              <small><TypeLabel name={t.name}/> {t.year}{suffix}　{t.title}　{kindLabel[t.status]}</small>
              <strong>{t.number} {t.name} ↗</strong><Tags name={t.name}/>
            </a>
            <Actions label={ward.name+" "+t.number+" "+t.name} source={t.url} params={{view:"names",year:t.year,target:JSON.stringify([t.url,t.number,t.name])}}/></div>
          ))}
          {matches.length > limit && <button className="more" onClick={() => expand(limit+20)}>さらに表示</button>}
        </>
      )}
      {view === "sources" &&
        sources.map((s) => (
          <a className="record" href={s.url} key={s.url}>
            <small>
              {s.year}{suffix}　{/[.]pdf/i.test(s.url) ? "PDF" : "HTML"}
            </small>
            <strong>{s.title} ↗</strong>
            {s.topics && <span>資料中の語句　{s.topics}</span>}
          </a>
        ))}
      {!(searching ? matches : bills ? results : sources).length && (
        <section className="empty">
          {searching ? "収録分に該当する議案名はありません。" : active && !q
            ? "現在、" + labels[group] + "と確認できた議案はありません。"
            : bills
              ? "該当する議案はありません。"
              : "該当する資料はありません。"}
          <p>
            <a href={active && ward.agenda ? ward.agenda : ward.url}>
              {active && ward.agenda
                ? "公式の提出予定案件を見る"
                : ward.name + "公式サイトで確認する"}{" "}
              ↗
            </a>
          </p>
        </section>
      )}
    </Frame>
  );
}
