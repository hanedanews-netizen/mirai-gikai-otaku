import { useState } from "react";
import Link from "next/link";
import Frame from "../frame";
import { wards } from "../data";
export function getStaticProps() {
  return {
    props: {
      list: wards().map(({ name, code, bills, pdfFocus }) => ({
        name,
        code,
        searchable: bills.length > 0 && !pdfFocus,
      })),
    },
  };
}
export default function Home({ list }) {
  const [q, set] = useState("");
  const filtered = list.filter((w) =>
    (w.name + w.code).includes(q.normalize("NFKC").trim()),
  );
  return (
    <Frame>
      <div className="bar">
        <h2>
          区を選ぶ <small>{filtered.length} / 23</small>
        </h2>
        <input
          type="search"
          aria-label="区を検索"
          placeholder="区名・自治体コードで検索"
          value={q}
          onChange={(e) => set(e.target.value)}
        />
      </div>
      <div className="grid">
        {filtered.map((w) => (
          <Link key={w.code} href={"/" + w.code + "/"} prefetch={false}>
            <small>{w.code}</small>
            {w.name}
            <em>{w.searchable ? "議案検索" : "PDF中心"}</em>
            <span>→</span>
          </Link>
        ))}
      </div>
      {!filtered.length && <p>該当する区がありません。</p>}
    </Frame>
  );
}
