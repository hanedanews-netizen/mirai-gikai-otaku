import { useState } from "react";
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
  return { props: { ward: wards().find((w) => w.code === params.code) } };
}
const labels = { ...BILL_STATUS_GROUP_LABELS, enacted: "可決" };
export default function Council({ ward }) {
  const [q, set] = useState("");
  const [group, select] = useState("all");
  const found = searchBills(ward.bills, q);
  const counts = countByStatusGroup(found);
  const results = filterByStatusGroup(found, group);
  return (
    <Frame ward={ward}>
      <div className="bar">
        <h2>
          議案一覧 <small>{ward.bills.length}件</small>
        </h2>
        <input
          type="search"
          placeholder="議案名・委員会で検索"
          aria-label="議案を検索"
          value={q}
          onChange={(e) => set(e.target.value)}
        />
      </div>
      <nav>
        {BILL_STATUS_GROUPS.map((k) => (
          <button
            type="button"
            key={k}
            aria-pressed={group === k}
            onClick={() => select(k)}
          >
            {labels[k]} {counts[k]}
          </button>
        ))}
      </nav>
      {ward.session && <p>{ward.session}（掲載分のみ）</p>}
      {results.map((b) => (
        <details key={b.number}>
          <summary>
            {b.number}　{b.name}
          </summary>
          <p>
            {b.result || labels[toBillStatusGroup(b.status)]}　
            {b.tags.map((t) => t.label).join("・")}
          </p>
          <a href={b.source}>議会の原資料を見る ↗</a>
        </details>
      ))}
      {!results.length && (
        <section className="empty">
          {ward.bills.length
            ? "該当する議案はありません。"
            : "この区の議案はまだ取り込んでいません。"}
          <p>
            <a href={ward.billsURL || ward.url}>
              {ward.label || ward.name + "議会で確認する"} ↗
            </a>
          </p>
        </section>
      )}
    </Frame>
  );
}
