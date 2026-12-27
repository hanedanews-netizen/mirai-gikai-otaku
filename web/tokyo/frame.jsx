import regions from "./regions.json";
import Head from "next/head";
import Link from "next/link";
const source =
  "https://github.com/hanedanews-netizen/mirai-gikai-otaku/tree/haneda/tokyo23";
export default function Frame({ ward, pref = ward?.code.slice(0,2), children }) {
  const title = pref ? "みらい議会＠" + (ward?.name || regions[pref]) : "みらい議会";
  return (
    <>
      <Head>
        <title>{title} | 羽田ゆきまさ版</title>
      </Head>
      <header>
        <Link href="/">
          <b>羽</b> 羽田ゆきまさ版 <strong>みらい議会</strong>
        </Link>
        {pref && <Link href={ward ? "/" + pref + "/" : "/"}>← {ward ? regions[pref] + "一覧" : "都道府県一覧"}</Link>}
      </header>
      <main>
        <section className="hero">
          <div>
            <small>{ward ? (ward.code.endsWith("000") ? "都道府県議会" : regions[pref]) + "　/　" + ward.code : pref ? "都道府県コード　" + pref : "全国47都道府県"}</small>
            <h1>{title}</h1>
            {ward ? (
              <a href={ward.url}>{ward.name}{ward.municipal ? '' : ['23100', '26100', '27100', '28100'].includes(ward.code) ? '会' : '議会'} 公式サイト ↗</a>
            ) : (
              <p>{pref ? "議会を選ぶか、自治体名や5桁の自治体コードで検索できます。収録範囲は自治体ごとに異なります。" : "都道府県議会と市区町村議会の議案や議会資料を調べられます。"}</p>
            )}
          </div>
          <svg viewBox="0 0 400 180" aria-hidden="true">
            <circle fill="#ffbd76" cx="263" cy="76" r="50" />
            <path
              fill="#6388ce"
              d="M0 180v-42h26v-27h31v21h24V80h30v30h35v-9h17v31h58V99h30v24h87V74h27v31h35v75Z"
            />
            <path
              fill="none"
              stroke="#ffefe1"
              strokeWidth="5"
              d="M146 180Q189 103 189 19Q190 103 233 180M172 93h34M162 126h54M164 180q25-65 51 0M179 59h20"
            />
            <path
              fill="#aacbff"
              d="M0 180v-20h69v-39h33v22h29v37h120v-39h24v-19h16V86h33v62h37v-20h39v52Z"
            />
          </svg>
        </section>
        {children}
      </main>
      <footer>
        これは政党チームみらいが運営しているものではありません。
        <br />
        <a href={source}>ソースコード（AGPL-3.0）↗</a>
      </footer>
    </>
  );
}
