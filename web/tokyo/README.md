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
- 13101〜13123 の ward.json に区名、5桁コード、各区公式サイト、議案を格納。区名と順序は[特別区協議会](https://www.tokyo-23city.or.jp/kikaku/link/tokubetsuku.html)を参照。議案は令和8年第4回定例会の大田区長提出の原案可決分35件、練馬区の可決分57件のみ。各議案の source に出典を記載。否決などの件数も収録分のみで、全議案の統計ではない。残る21区は議会リンクのみ。
- 自動更新、管理画面、Supabase、AI、意見投稿はこの静的版には接続していない。全データが公開されるので非公開資料や個人の投稿を入れない。
