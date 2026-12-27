import { useState } from "react";
import Link from "next/link";
import Frame from "./frame";
export default function Directory({ list, pref }) {
  const [q, set] = useState("");
  const [area, select] = useState(0);
  const areas = pref === "13" ? ["すべて","23区","多摩の市","多摩の町村","島しょ"] : ["すべて","市","町","村"];
  const assembly = list.find(w => w.region === 0);
  const municipalities = list.filter(w => w.region !== 0);
  const filtered = municipalities.filter((w) =>
    (!area || area === w.region) && [w.name, w.code, ...w.aliases.flat()].some(value => value.normalize("NFKC").includes(q.normalize("NFKC").replace(/\s/g, ""))),
  );
  return (
    <Frame pref={pref}>
      {(!q.trim() || [assembly.name+"議会", assembly.code].some(s => s.includes(q.normalize("NFKC").trim()))) && <section>
        <h2>都道府県議会</h2>
        <div className="assembly">
          <Link href={"/" + assembly.code + "/"} prefetch={false}>
            <small>{assembly.code}</small>
            {assembly.name}議会
            <em>{assembly.label}</em>
            <span>→</span>
          </Link>
        </div>
      </section>}
      <div className="bar">
        <h2>
          市区町村を選ぶ <small>{filtered.length} / {municipalities.length}</small>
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
        {areas.map((label,i) => (!i || list.some(w => w.region === i)) && <button key={label} aria-pressed={area === i} onClick={() => select(i)}>{label}</button>)}
      </nav>
      {list.some(w => w.aliases.length) && <p className="notice">行政区名や区コードでも検索できます。議案は市議会のページに掲載しています。</p>}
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
      {!filtered.length && <p>該当する市区町村がありません。</p>}
    </Frame>
  );
}
