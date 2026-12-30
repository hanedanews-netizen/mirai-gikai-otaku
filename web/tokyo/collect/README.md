# みらい議会　公式原典の追加調査

自治体ごとの登録済みURLから資料を探し、人が照合するためのJSONLを出力する。議会の種類や規模による分岐はない。採否の確定、DBへの登録、公開機能は含まない。

## 実行環境

Python 3.11以降、lxml、Poppler の `pdfinfo`、`pdftotext` を使う。画像PDFでは `pdftoppm` と Tesseract の日本語辞書を使う。Debian系のパッケージ名は `poppler-utils`、`tesseract-ocr`、`tesseract-ocr-jpn`、`tesseract-ocr-jpn-vert`。辞書は `tesseract --list-langs` で確認できる。画像ページで日本語OCRが使えなければ未読として残す。

`collect` ディレクトリの親から実行する。

```sh
python -m pip install -r collect/requirements.txt
python -m unittest collect.test_collect
python -m collect --input councils.jsonl --output review.jsonl --cache cache/collect
```

単体試験では外部へ接続しない。本番の入力には、既に自治体公式と確認した種URLだけを渡す。利用者が任意に指定できるURLは渡さない。1議会1行、UTF-8形式で、コードは先頭ゼロを含む5桁の文字列とする。

```json
{"code":"00001","name":"例示町","pref":"例示県","urls":["https://town.example/council/"]}
```

上記は書式用の架空例。公式URLが分からないときは `urls` を空配列にする。空配列は `no_url` と記録する。重複コード、壊れたJSONなどは通信前に入力全体を差し戻す。出力とキャッシュは別に置き、公開ディレクトリを使わない。

## 日次処理からの呼び出し

```python
from pathlib import Path
from collect import Config, collect_one

def review_council(registered_row, approved_hosts):
    config = Config(
        cache_dir=Path("cache/collect"),
        allowed_hosts=tuple(approved_hosts),
        limit=30, delay=1.5, timeout=15, max_seconds=120,
    )
    return list(collect_one(registered_row, config))
```

`allowed_hosts` を指定したときは入口を含むすべてのURLが完全一致の対象。ホスト名だけを渡す。省略時は当該議会の種URLに含まれるホストのみ。CLIでは `--allow-host` を複数指定できるが、その実行全体に適用されるため、個別の許可リストがある場合は1議会ずつ実行する。外部委託の会議録サービスも登録が必要。許可外の検索先は `out_of_scope` として確認に回す。

1議会のソフト期限は `--max-seconds` で指定する。DNS解決や外部ツールの終了まで時間を要することがある。厳格な制限には、呼び出し側で議会ごとに別プロセスを起動し期限を設定する。CPU、メモリー、一時ファイル容量の上限を設け、PDF解析には権限を限定した実行環境を使う。

## 調査範囲と制御

| オプション | 既定 | 動作 |
|---|---:|---|
| `--limit` | 30 | 1議会の調査項目上限、HTTP要求上限の双方に適用。最大48。HTTP要求数にrobots.txtと転送を含む |
| `--max-depth` | 4 | 通常のリンク追跡の深さ。0なら入口のみ。本文フレームも件数上限内で取得 |
| `--delay` | 1.5 | 同一ホストへの待機秒。下限1秒。robots.txtの指定を優先 |
| `--timeout` | 15 | 通信タイムアウト秒 |
| `--max-seconds` | 180 | 1議会のソフト期限秒 |
| `--max-bytes` | 24000000 | 応答本文の容量上限 |
| `--max-pages` | 80 | PDF1件の読み取りページ数上限 |
| `--ocr` | auto | autoは日本語抽出が少ないページ、alwaysは先頭から、offは文字層のみ |
| `--ocr-pages` | 8 | PDF1件のOCR試行ページ数上限 |
| `--ttl-hours` | 24 | キャッシュ再利用時間。0なら毎回差分を確認 |
| `--refresh` | 無効 | 期限内もHTTPの差分を確認。保守・アクセス制限を解除しない |
| `--offline` | 無効 | 通信せず同じ解析条件の保存結果を参照。未保存はoffline_miss |
| `--no-search-forms` | 無効 | 公開会議録検索フォームの送信を停止 |

議員提出議案、議決結果、広報・別冊、予算決算や委員会の審査報告、会議録、録画の目次などに優先順位を付ける。HTML、フレーム、PDFを対象とし、録画の視聴や文字起こしは行わない。HTMLのスクリプトは実行しない。VOICESの公開検索は、登録ホストの既知の詳細検索画面で同一パス向けフォームを確認した場合に「附帯決議」「付帯決議」を送信する。結果の会議録へ到達できなければ人が確認する。Kensaku等でセッション識別子が必要な場合、認証画面、JavaScript操作を要するシステムも個別に確認する。全国で同じ手順を適用しても、全サイトで検索が成立する保証はない。

HTTPS、標準ポート、許可ホストに限定する。HTTPのみの入口は `http_deferred` とする。接続直前にDNSの全応答を検査し、公開アドレスだけであることを確認し、IPを固定して元ホスト名でTLS証明書を照合する。転送ごとにホストとrobots.txtを確認する。Cookieや認証情報を送らない。Linuxでは共通キャッシュのファイルロックで同一ホストへの並行接続を抑える。通信失敗時は同じ実行中に自動再送しない。

## 結果の読み方

1行に1件の調査記録を出す。種URL、検索画面、原典、上限による未読、未登録の検索先等を含むため、行数は確認できた議会数と異なる。検索式が異なる同一URLは `query` で区別する。

- `code`、`name`、`pref` が対象議会。`url` は原典または保留先、`source_url` はリンク元。安全に出力できないURLは空欄にする。
- `kind`、`title`、`query`、`method`、`chars` は資料の種類・見出し・フォーム検索語・抽出方法・文字数。`checked_at` はUTCの確認日時。`sha256` は取得した本文バイト列のハッシュ。
- `status` が処理結果、`http_status` が取得できたHTTP応答コード。`ok` は解析が完了したという意味。議会の決議や採決の有無を表さない。`partial` は一部未読。`limit`、`time_limit`、`offline_miss` は調査範囲の不足を示す。
- `maintenance` は保守の明示、`unavailable` は理由不明の503、`rate_limited` は429。`blocked`、`robots_denied`、`robots_unavailable` はアクセス見送り。`network_error`、`tls_error`、`timeout` は通信失敗。これらを「非公表」「該当なし」としない。
- `hits` に `page`（PDFは1始まり、HTMLはnull）、`term`、`excerpt`、`flags`、`method` を収める。縦書きや空白で分かれた語を正規化し、語順が逆の候補も拾う。抜粋は読み順や空白を変換した確認用の文字列。引用には原本を使う。
- `review_required` は確認の優先度、`reason` は保留理由。議案番号、議会名、会期、委員会と本会議の別、原案と付帯決議それぞれの採否を原本と突き合わせる。国会や審議会の決議、他自治体への言及、案や仮定の発言、付帯意見は区別する。
- PDFでは `pages`、`scanned_pages`、`ocr_pages`、`unread_pages` も記録する。文字層と画像の混在、複雑な表組み、画像の読取不足で見落としがあり得る。上限より後ろのページは未読で、`unread_pages` の個別列挙の対象外。

## 中断・再開と差分

解析済みの確認記録と安全なリンク、検証用のETag等を資料単位で保存する。HTMLやPDFの原本、ログイン情報、セッション、作業パスは記録しない。PDFは処理中だけ一時的に置き、通常終了時に削除する。強制終了後には作業ディレクトリの残存物を確認する。

同じ入力とキャッシュで再実行すると、処理済み資料の有効期限内は通信せずに巡回を復元する。`fetch_state` の `cached` は保存結果、`not_modified` は304応答、`same_content` は内容ハッシュ一致、`changed` は改訂、`downloaded` は初回、`not_fetched` は取得未完了。OCR環境や処理条件を変更すると別の解析として扱う。

CLIは正常終了時のみ出力を置き換える。終了コード0は収集処理完了で、未読の有無は各行で確認する。入力や設定の不備は2、中断は130。標準エラーには議会数・記録数・状態別件数を出す。
