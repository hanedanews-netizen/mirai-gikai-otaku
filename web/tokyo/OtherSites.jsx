import { useState } from "react";
import regions from "./regions.json";
import sites from "./other-sites.json";

const groups = {};
for (const site of sites) {
  const id = site.code.slice(0, 2);
  (groups[id] ??= []).push(site);
}

function RegionalLinks({ id }) {
  const local = groups[id] || [];
  const byCode = new Map();
  for (const site of local) {
    if (!byCode.has(site.code)) byCode.set(site.code, []);
    byCode.get(site.code).push(site);
  }
  return (
    <section className="other-sites" aria-labelledby="other-title">
      <h2 id="other-title">各地の方が運営する「みらい議会」</h2>
      {local.length ? <>
        <p>{regions[id]}の外部サイト {local.length}件です。類似の議会情報サイトも含みます。羽田ゆきまさ版の検索対象には含まれません。</p>
        <nav aria-label={regions[id] + "の外部サイト"}>
          {[...byCode].map(([code, entries]) => (
            <div className="local-sites" key={code} data-place={code}>
              {entries.map(({ name, url }) => (
                <a key={url} href={url} target="_blank" rel="noopener noreferrer">
                  <strong>{name} ↗</strong>
                  <span>{new URL(url).hostname}</span>
                </a>
              ))}
            </div>
          ))}
        </nav>
      </> : <p>現在、{regions[id]}の外部サイトは登録されていません。</p>}
    </section>
  );
}

export default function OtherSites({ areas, pref }) {
  const [selected, select] = useState("");
  if (pref) return <RegionalLinks id={pref} />;
  return (
    <section className="other-sites" aria-labelledby="other-title">
      <h2 id="other-title">各地の方が運営する「みらい議会」</h2>
      <p>都道府県を選ぶと、地域の有志などが運営する外部サイトを表示します。類似の議会情報サイトも含みます。</p>
      {areas.map(({ name, items }) => {
        const available = items.filter(({ id }) => groups[id]);
        if (!available.length) return null;
        const active = available.some(({ id }) => selected === id);
        const panel = "other-" + items[0].id;
        return (
          <div key={name} className="other-area">
            <h3>{name}</h3>
            <div className="other-prefs">
              {available.map(({ id }) => (
                <button key={id} type="button" aria-expanded={selected === id}
                  aria-controls={panel} onClick={() => select(selected === id ? "" : id)}>
                  <small>{id}</small> {regions[id]}
                  <span>{groups[id].length}件</span>
                  <b aria-hidden="true">{selected === id ? "−" : "＋"}</b>
                </button>
              ))}
            </div>
            <div id={panel} hidden={!active}>
              {active && (
                <nav aria-label={regions[selected] + "の外部サイト"}>
                  {groups[selected].map(({ name, url }) => (
                    <a key={url} href={url} target="_blank" rel="noopener noreferrer">
                      <strong>{name} ↗</strong>
                      <span>{new URL(url).hostname}</span>
                    </a>
                  ))}
                </nav>
              )}
            </div>
          </div>
        );
      })}
      <p>掲載先は{sites.length}件です。羽田ゆきまさ版の議案名検索には含まれません。<br />
        <a href="https://mirai-gikai-map.vercel.app/" target="_blank" rel="noopener noreferrer">みらい議会マップ（非公式）↗</a>
        {"　"}<a href="https://github.com/OchiK/mirai-gikai-map/blob/main/data/sites.yaml" target="_blank" rel="noopener noreferrer">リンク集の出典 ↗</a>
      </p>
    </section>
  );
}
