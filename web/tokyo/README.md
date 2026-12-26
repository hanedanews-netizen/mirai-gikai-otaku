# 羽田ゆきまさ版 みらい議会＠東京23区

区議会の議案を検索する静的な試作版。チームみらいの [公式ソース](https://github.com/team-mirai/mirai-gikai/tree/a2a6e41c70242675467d76cd5ac384bef4898ac1) から検索、ステータス集計とそのテストを移植し、区選択、表示、データは独自に作成した。AGPL-3.0。区議会・政党の公式サービスではない。

## ビルド

Node.js 24 でリポジトリ内の web/tokyo に移動し、以下を実行する。親の Next.js アプリは起動不要。

```sh
npm ci
npm run build
mkdir -p /tmp/wards-preview/gikai
cp -R out/. /tmp/wards-preview/gikai/
python -m http.server 8023 --bind 127.0.0.1 --directory /tmp/wards-preview
```

別端末で同じディレクトリから以下を実行する。Python の playwright と /usr/bin/chromium を使用する。

```sh
python check.py http://127.0.0.1:8023/gikai/
```

- 既定は /gikai/ 。別の配置先は `BASE_PATH=/miraigikai npm run build` または `BASE_PATH='' npm run build` で再生成する。ルート以外では先頭の / を付け、末尾の / を除く。
- out の中身だけを指定パスへ置く。GitHub Pages の Jekyll を使う場合は _next の静的ファイルが除外されないように設定し、CSS、JS、データの配信を確認する。リポジトリを改名した場合は frame.jsx の source を配信元の公開ソースに合わせて再生成する。
- 13101〜13123 の ward.json に区名、5桁コード、各区公式サイト、議案を格納。区名と順序は[特別区協議会](https://www.tokyo-23city.or.jp/kikaku/link/tokubetsuku.html)を参照。対象期間は2022〜2026年（墨田区・荒川区は年度）。2026年12月26日に公式HTMLとPDFを巡回。sources に会期名、URL、確認日、PDFから抽出できた語句を保存。年は各議会の会期表記に準拠。委員会名や議案番号が取得できない場合は空欄。
- 14区は可決・否決を機械判定できた行を検索対象とした。大田区は区長提出分。区ごとに掲載の範囲や時点が異なり、全議案・全採決の集計には利用できない。番号がない場合は会期と名称で重複を除いたため同名案件をまとめる場合がある。正確な内容は公式サイトの原資料を確認すること。
- 千代田・新宿・文京・江東・品川・渋谷・豊島・北・板橋の9区はPDF資料単位。資料中の語句は固定語彙と抽出テキストの照合結果で、画像PDFでは省略される。議案単位の審議結果に変換していない。
- 自動更新、管理画面、Supabase、AI、意見投稿はこの静的版には接続していない。一般公開データのみを扱う。
