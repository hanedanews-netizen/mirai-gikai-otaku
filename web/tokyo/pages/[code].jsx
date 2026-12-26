import { useMemo, useState } from "react";
import Frame from "../frame";
import { wards } from "../data";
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
    paths: wards().map(({ code }) => ({ params: { code } })),
    fallback: false,
  };
}
export function getStaticProps({ params }) {
  const { bills, ...ward } = wards().find((w) => w.code === params.code);
  const refs = new Map(ward.sources.map((s, i) => [s.url, i]));
  const entries = bills.map((b) => [
    refs.get(b.source),
    b.number,
    b.name,
    b.result,
    b.tags[0]?.label || "",
  ]);
  return { props: { ward, entries } };
}
const labels = { ...BILL_STATUS_GROUP_LABELS, enacted: "可決" };
export default function Council({ ward, entries }) {
  const records = useMemo(
    () =>
      entries.map(([id, number, name, result, label]) => {
        const source = ward.sources[id];
        return {
          year: source.year,
          session: source.title,
          number,
          name,
          result,
          status: result.includes("否決") ? "rejected" : "enacted",
          source: source.url,
          tags: label ? [{ label }] : [],
        };
      }),
    [ward, entries],
  );
  const [q, set] = useState("");
  const [group, select] = useState("all");
  const [year, choose] = useState(2026);
  const [limit, expand] = useState(20);
  const [view, show] = useState(records.length ? "bills" : "sources");
  const bills = view === "bills";
  const inYear = (x) => !year || x.year === year;
  const docs = ward.sources.filter(inYear);
  const found = searchBills(records.filter(inYear), q);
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
            議決資料
          </button>
        </nav>
      </div>
      <nav aria-label="対象年" className="years">
        {[2026, 2025, 2024, 2023, 2022, 0].map((y) => (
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
              : "5年分"}
          </button>
        ))}
      </nav>
      <p className="notice">
        {bills
          ? "公式資料から可決・否決を抽出できた議案を掲載しています。件数は収録分です。"
          : "会期ごとの公式資料を開けます。"}
        {!records.length &&
          " この区はPDF資料を掲載しています。議案別の集計は未収録です。"}{" "}
        原文は各区議会の資料でご確認ください。
      </p>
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
      {bills && (
        <nav aria-label="審議状況">
          {BILL_STATUS_GROUPS.map((k) => (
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
          {bills ? "該当する議案はありません。" : "該当する資料はありません。"}
        </section>
      )}
    </Frame>
  );
}
