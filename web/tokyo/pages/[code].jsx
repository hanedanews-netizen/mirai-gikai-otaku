import { useMemo, useState } from "react";
import Frame from "../frame";
import { codes, loadWard, directory } from "../data";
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
  if (regions[params.code]) return { props: { pref: params.code, list: directory(params.code) } };
  const { bills, ...ward } = loadWard(params.code);
  const refs = new Map(ward.sources.map((s, i) => [s.url, i]));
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
  return { props: { ward, entries } };
}
const labels = {
  ...BILL_STATUS_GROUP_LABELS,
  enacted: "可決",
  waiting: "提出予定",
};
export default function Page(props) {
  return props.pref ? <Directory key={props.pref} {...props} /> : <Council key={props.ward.code} {...props} />;
}
function Council({ ward, entries }) {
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
  const [q, set] = useState("");
  const [group, select] = useState("all");
  const years = [...new Set(ward.sources.map((s) => s.year))];
  const [year, choose] = useState(years[0]);
  const [limit, expand] = useState(20);
  const latestBills = records.some(b => b.year === years[0]);
  const [view, show] = useState(latestBills ? "bills" : "sources");
  const bills = view === "bills";
  const inYear = (x) => !year || x.year === year;
  const docs = ward.sources.filter(inYear);
  const active = group === "deliberating" || group === "waiting";
  const inProgress = records.filter((b) =>
    ["introduced", "preparing"].includes(b.status),
  );
  const found = searchBills(active ? inProgress : records.filter(inYear), q);
  const counts = countByStatusGroup(found);
  const results = filterByStatusGroup(found, group);
  const sources = docs.filter((s) =>
    (s.title + s.topics).normalize("NFKC").includes(q.normalize("NFKC").trim()),
  );
  function reset() {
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
      <div className="bar">
        <h2>{ward.name}議会</h2>
        <nav aria-label="表示内容">
          {records.length > 0 && (
            <button
              type="button"
              aria-pressed={bills}
              onClick={() => {
                if (!records.some(inYear)) choose(0);
                show("bills");
                reset();
              }}
            >
              議案一覧
            </button>
          )}
          <button
            type="button"
            aria-pressed={!bills}
            onClick={() => {
              show("sources");
              reset();
            }}
          >
            議会資料
          </button>
        </nav>
      </div>
      <nav aria-label="最新の状況" className="current">
        <button
          type="button"
          aria-pressed={!active}
          onClick={() => {
            reset();
            show(latestBills ? "bills" : "sources");
            choose(years[0]);
          }}
        >
          最新順
        </button>
        {["deliberating", "waiting"].map((k) => (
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
      {!active && years.length > 0 && (
        <nav aria-label="対象年" className="years">
          {[...years, 0].map((y) => (
            <button
              key={y}
              type="button"
              aria-pressed={year === y}
              onClick={() => {
                choose(y);
                reset();
              }}
            >
              {y
                ? y +
                  ([7, 18].includes(Number(ward.code) - 13100) ? "年度" : "年")
                : years.length + "年分"}
            </button>
          ))}
        </nav>
      )}
      <p className="notice">
        {!years.length ? "年別の議会資料は未収録です。公式サイトをご確認ください。" : active
          ? "公式資料で状況を確認できた議案を、会期をまたいで表示します。"
          : "新しい会期から表示しています。件数は収録分です。議案ごとの掲載がない会期もあります。PDFなどのリンクは各議会の掲載情報に基づきます。"}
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
          <small>選択した期間の最新資料</small>
          <strong>{docs[0].title} ↗</strong>
        </a>
      )}
      {!years.length && !active && ward.guides?.length > 0 && (
        <section>
          <h2>公式サイトの資料案内</h2>
          {ward.guides.map(g => <a key={g.url} className="record" href={g.url}>{g.title} ↗</a>)}
        </section>
      )}
      <div className="bar">
        <h2>
          {bills ? "議案" : "資料"}{" "}
          <small>{bills ? results.length : sources.length}件</small>
        </h2>
        <input
          type="search"
          aria-label="検索"
          placeholder={
            bills ? "議案名・委員会で検索" : "会期・資料のキーワードで検索"
          }
          value={q}
          onChange={(e) => {
            set(e.target.value);
            expand(20);
          }}
        />
      </div>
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
                {b.session}　{labels[toBillStatusGroup(b.status)]}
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
      {!bills &&
        sources.map((s) => (
          <a className="record" href={s.url} key={s.url}>
            <small>
              {s.year}　{/[.]pdf/i.test(s.url) ? "PDF" : "HTML"}
            </small>
            <strong>{s.title} ↗</strong>
            {s.topics && <span>資料中の語句　{s.topics}</span>}
          </a>
        ))}
      {!(bills ? results : sources).length && (
        <section className="empty">
          {active && !q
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
