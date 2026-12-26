import Link from "next/link";
import Frame from "../frame";
import regions from "../regions.json";
import { codes } from "../data";

export function getStaticProps() {
  const all = codes();
  const prefs = Object.keys(regions).sort().map(id => ({
    id, count: all.filter(code => code.startsWith(id)).length,
  }));
  return { props: { prefs, total: all.length } };
}

export default function Home({ prefs, total }) {
  return (
    <Frame>
      <div className="bar">
        <h2>都県を選ぶ <small>1都6県・{total}市区町村</small></h2>
      </div>
      <nav className="prefectures" aria-label="関東の都県">
        {prefs.map(({ id, count }) => (
          <Link key={id} href={"/" + id + "/"} prefetch={false}>
            <small>{id}</small>
            <strong>{regions[id]}</strong>
            <span>{count}市区町村</span>
            <b aria-hidden="true">→</b>
          </Link>
        ))}
      </nav>
      <p className="notice">東京都の特別区は区ごとに、政令指定都市の行政区は市ごとに掲載しています。</p>
    </Frame>
  );
}
