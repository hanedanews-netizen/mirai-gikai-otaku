import "../style.css";

const source =
  "https://github.com/hanedanews-netizen/mirai-gikai-otaku/tree/haneda/tokyo23";

export default function App({ Component, pageProps }) {
  return (
    <>
      <Component {...pageProps} />
      <footer id="about" aria-labelledby="about-title">
        <h2 id="about-title">このサイトについて</h2>
        <p>
          「みらい議会｜羽田ゆきまさ版」は、全国の地方議会の情報をより身近にするために、羽田ゆきまさが個人で作成・運営しています。
          基本機能は、チームみらいが公開している「みらい議会」を参考に作成しました。
          <strong>今後は、羽田ゆきまさ版独自の機能を追加する予定です。</strong>
          追加する機能の内容や公開時期は、今後変更される場合があります。
        </p>
        <p>
          本サイトは、政党「チームみらい」や各自治体・各議会が作成・運営する公式サイトではありません。
        </p>
        <p>
          各自治体・各議会の公開資料をもとに、情報を独自に収集・整理しています。自動処理による誤りや、未収録の情報、更新の遅れが生じる場合があります。正確な内容は各議会の公式資料でご確認ください。
        </p>
        <p>チームみらいの皆さまの先駆的な取り組みと、ソースコードの公開に心より感謝申し上げます。</p>
        <nav aria-label="関連サイトとソースコード">
          <a href="https://gikai.team-mir.ai/">チームみらい公式「みらい議会」↗</a>
          <a href="https://github.com/team-mirai/mirai-gikai">オリジナルのソースコード ↗</a>
          <a href={source}>羽田ゆきまさ版のソースコード（AGPL-3.0）↗</a>
        </nav>
        <p className="site-credit">
          <strong>作成・運営　羽田ゆきまさ</strong>
          <span>© 2026 羽田ゆきまさ</span>
        </p>
      </footer>
    </>
  );
}
