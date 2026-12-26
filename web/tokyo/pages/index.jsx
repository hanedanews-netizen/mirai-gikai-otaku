import { useState } from "react";
import Link from "next/link";
import Frame from "../frame";
import { wards } from "../data";
export function getStaticProps() {
  return {
    props: {
      list: wards().map(({ name, code, bills, sources, pdfFocus }) => ({
        name,
        code,
        region: code < 13200 ? 1 : code < 13300 ? 2 : code < 13361 ? 3 : 4,
        label: pdfFocus ? "PDF中心" : bills.length ? "議案検索" : sources.length ? "議会資料" : "公式サイト",
      })),
    },
  };
}
export default function Home({ list }) {
  const [q, set] = useState("");
  const [area, select] = useState(0);
  const areas = ["すべて","23区","多摩の市","多摩の町村","島しょ"];
  const filtered = list.filter((w) =>
    (!area || area === w.region) && (w.name + w.code).includes(q.normalize("NFKC").trim()),
  );
  return (
    <Frame>
      <div className="bar">
        <h2>
          自治体を選ぶ <small>{filtered.length} / {list.length}</small>
        </h2>
        <input
          type="search"
          aria-label="自治体を検索"
          placeholder="市区町村名・自治体コードで検索"
          value={q}
          onChange={(e) => set(e.target.value)}
        />
      </div>
      <nav aria-label="地域">
        {areas.map((label,i) => <button key={label} aria-pressed={area === i} onClick={() => select(i)}>{label}</button>)}
      </nav>
      {areas.map((label,i) => {
        const group = filtered.filter(w => w.region === i);
        return group.length ? <section key={label}>
        <h2>{label} <small>{group.length}</small></h2>
        <div className="grid">
        {group.map((w) => (
          <Link key={w.code} href={"/" + w.code + "/"} prefetch={false}>
            <small>{w.code}</small>
            {w.name}
            <em>{w.label}</em>
            <span>→</span>
          </Link>
        ))}
      </div>
      </section> : null;
      })}
      {!filtered.length && <p>該当する自治体がありません。</p>}
    </Frame>
  );
}
