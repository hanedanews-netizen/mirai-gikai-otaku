import { useState } from "react";
import { useRouter } from "next/router";
import Link from "next/link";
import Frame from "../frame";
import regions from "../regions.json";
import { codes } from "../data";

export function getStaticProps() {
  const all = codes();
  const prefs = Object.keys(regions).sort().map(id => ({
    id, count: all.filter(code => code.startsWith(id)).length,
  }));
  const end = new Date(Date.now()+9*3600000).getUTCFullYear();
  return { props: { prefs, total: all.length, end } };
}

export default function Home({ prefs, total, end }) {
  const {basePath} = useRouter();
  const [data, loaded] = useState(null);
  const [query, search] = useState("");
  const [limit, expand] = useState(20);
  const [state, status] = useState("");
  async function submit(e) {
    e.preventDefault();
    const q = new FormData(e.currentTarget).get("keyword").normalize("NFKC").trim();
    search(q);
    expand(20);
    if (data || !q) return;
    status("検索中…");
    try {
      const response = await fetch(basePath+"/titles.json");
      if (!response.ok) throw Error();
      loaded(await response.json());
      status("");
    } catch { status("検索データを読み込めませんでした。もう一度お試しください。"); }
  }
  const terms = query.split(/\s+/);
  const hits = data && query ? data.rows.filter(([year,code,no,name]) => {
    const text = (data.councils[code]+no+name).normalize("NFKC").replace(/\s/g,"");
    return year >= end-4 && year <= end && terms.every(t => text.includes(t));
  }) : [];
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
      <h2>関東の議案名をまとめて検索</h2>
      <p className="notice">直近5年の収録分が対象です。議案名の候補も含みます。年は資料の掲載年・会期に基づき、提出年と異なる場合があります。未収録の自治体は各ページの「議案名検索」から公式サイトを外部検索できます。</p>
      <form className="bar" onSubmit={submit}>
        <input name="keyword" type="search" aria-label="関東の議案名検索" placeholder="例　大田区 補正予算" />
        <button type="submit" disabled={state==="検索中…"}>検索</button>
      </form>
      <p aria-live="polite">{state || (query && data && "「"+query+"」の検索結果　"+hits.length+"件")}</p>
      {hits.slice(0,limit).map(([y,c,no,name,id],i) => (
        <a key={i} className="record name-hit" href={data.urls[id]}>
          <small>{y}{["13107","13118"].includes(c) ? "年度" : "年"}　{data.councils[c]}</small>
          <strong>{no} {name} ↗</strong>
        </a>
      ))}
      {hits.length>limit && <button className="more" onClick={()=>expand(limit+20)}>さらに表示</button>}
    </Frame>
  );
}
