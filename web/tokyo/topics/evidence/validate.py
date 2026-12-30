"""Check the public vote records offline, before passing them to a renderer."""
from __future__ import annotations

import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import unquote, urlsplit


DIRECTORY = Path(__file__).resolve().parent
CASES = DIRECTORY / "cases.json"
REGISTER = DIRECTORY / "reviewed.json"
FIELDS = {"code", "name", "date", "kind", "number", "target", "body", "result", "summary", "sources"}
LABELS = {"kind": {"付帯決議", "公共施設"}, "body": {"本会議", "委員会"}, "result": {"可決", "否決"}}
DRAFT = re.compile(r"未確認|未判定|確認中|要確認|採否不明|審議中|未取得|非公開|内部用|仮置き|台帳|調査用|事例候補|TODO|(?:^|\s)(?:[A-Za-z]:)?[/\\]|https?://", re.I)


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _object(pairs):
    seen = {}
    for key, value in pairs:
        _check(key not in seen, "JSONのキーが重複しています")
        seen[key] = value
    return seen


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_object)


def _public_text(value, key, limit):
    _check(isinstance(value, str) and value.strip() == value and 0 < len(value) <= limit,
           f"{key} は1〜{limit}文字の文字列で指定してください")
    _check(all(unicodedata.category(ch)[0] != "C" for ch in value)
           and not re.search(r"[<>]", value) and not DRAFT.search(value),
           f"{key} に非公開の記述か対象外の文字があります")


def _register():
    book = _read(REGISTER)
    _check(isinstance(book, dict) and book, "確認済み団体の一覧が必要です")
    for code, entry in book.items():
        _check(re.fullmatch(r"[0-9]{5}", code) and 1 <= int(code[:2]) <= 47
               and isinstance(entry, dict) and set(entry) == {"name", "prefixes", "records"},
               "確認済み団体の登録形式を確認してください")
        _public_text(entry["name"], "name", 40)
        _check(isinstance(entry["prefixes"], list) and entry["prefixes"],
               "原典の公表先が必要です")
        for prefix in entry["prefixes"]:
            _check(isinstance(prefix, str)
                   and re.fullmatch(r"https://(?:[a-z0-9-]+[.])+[a-z]{2,}(?:/[A-Za-z0-9_-]+)*/", prefix),
                   "公表先はホスト名の後に / を含むHTTPSの接頭辞で指定してください")
        records = entry["records"]
        _check(isinstance(records, dict)
               and all(isinstance(d, str) and re.fullmatch(r"[a-f0-9]{64}", d)
                       for d in records.values()), "事例の照合値が不正です")
    return book


def _source(source, prefixes):
    _check(isinstance(source, dict) and set(source) == {"url", "locator"}, "出典にはurlとlocatorが必要です")
    url, locator = source["url"], source["locator"]
    _public_text(locator, "locator", 140)
    _check(len(locator) >= 3, "出典の該当箇所を特定してください")
    _check(isinstance(url, str) and 0 < len(url) <= 2048 and not re.search(r'[\s\\<>"\'\x00-\x1f\x7f]', url),
           "原典URLが不正です")
    parts = urlsplit(url)
    _check(parts.scheme == "https" and parts.netloc == parts.hostname
           and not parts.username and not parts.password
           and any(url.startswith(prefix) for prefix in prefixes),
           "この団体の確認済み公表先に一致するHTTPS原典URLが必要です")
    path = unquote(parts.path)
    _check(not re.search(r"(?:^|/)\.{1,2}(?:/|$)|[\\\x00-\x1f\x7f]|%[a-fA-F0-9]{2}", path)
           and not path.startswith("//") and path != "/", "原典URLのパスが不正です")
    if parts.query:
        # VOICESの恒久的な発言リンク以外に一時ID等を含む検索URLを採用しない。
        match = re.fullmatch(r"ACT=203&FINO=([1-9][0-9]*)&HUID=([1-9][0-9]*)", parts.query)
        _check(parts.hostname.endswith(".gijiroku.com") and path == "/voices/cgi/voiweb.exe"
               and match and parts.fragment == "HUID" + match.group(2),
               "固定の発言リンクを指定してください")
    if path.lower().endswith(".pdf"):
        marker = re.fullmatch(r"page=([1-9][0-9]*)", parts.fragment)
        _check(marker and re.search(r"(?<![0-9])" + marker.group(1) + r"頁", locator),
               "PDFには#page=と同じPDF頁をlocatorにも指定してください")
    elif "/video/" in path:
        _check(re.search(r"\b[0-9]{1,3}:[0-5][0-9]\b", locator), "録画の該当時刻が必要です")
    elif not parts.query:
        _check(not parts.fragment or re.fullmatch(r"[A-Za-z0-9_-]+", parts.fragment), "原典URLの位置指定が不正です")
    return url


def _row(row, register):
    _check(isinstance(row, dict) and set(row) == FIELDS, "必須項目の欠落または公開対象外の項目があります")
    for field, values in LABELS.items():
        _check(isinstance(row[field], str) and row[field] in values, f"{field} の値が対象外です")
    for key, limit in [("name", 40), ("number", 48), ("target", 140), ("summary", 220)]:
        _public_text(row[key], key, limit)
    code = row["code"]
    _check(isinstance(code, str) and re.fullmatch(r"[0-9]{5}", code)
           and 1 <= int(code[:2]) <= 47 and code in register
           and register[code]["name"] == row["name"], "団体コードと名称が確認済み団体に一致しません")
    day = row["date"]
    _check(isinstance(day, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?", day),
           "日付はYYYY-MM-DD、会期はYYYY-MMで指定してください")
    date.fromisoformat(day + "-01" if len(day) == 7 else day)
    _check(re.fullmatch(r"[一-龥ぁ-んァ-ヶ]*第[1-9][0-9]*号", row["number"]), "議案番号を正式な種別と半角数字で指定してください")
    _check(not (("否決" in row["summary"] and row["result"] == "可決")
                or ("可決" in row["summary"] and row["result"] == "否決")), "結果と説明が矛盾しています")
    _check(isinstance(row["sources"], list) and row["sources"], "原典が必要です")
    urls = [_source(s, register[code]["prefixes"]) for s in row["sources"]]
    _check(len(set(urls)) == len(urls), "同じ原典の該当箇所が重複しています")
    if row["body"] == "委員会":
        _check("委員会" in row["sources"][0]["locator"], "採決した委員会の名称を記載してください")


def _key(row):
    return "/".join(row[v] for v in ("date", "kind", "body", "number"))


def _digest(row):
    payload = json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(payload.encode("utf-8")).hexdigest()


def _validated(data, register, require_review):
    _check(isinstance(data, list) and data, "事例を1件以上含む配列が必要です")
    events = {}
    for index, row in enumerate(data, 1):
        try:
            _row(row, register)
            day = row["date"]
            key = (row["code"], day[:7], row["kind"], row["body"], row["number"])
            previous = events.setdefault(key, set())
            _check(day not in previous and day[:7] not in previous and not (len(day) == 7 and previous),
                   "同じ採決が重複しています。原典の追加は同じ事例のsourcesで行ってください")
            previous.add(day)
        except ValueError as exc:
            raise ValueError(f"{index}件目の検証に失敗しました。{exc}") from exc
    if require_review:
        for index, row in enumerate(data, 1):
            digest = register[row["code"]]["records"].get(_key(row))
            _check(digest == _digest(row), f"{index}件目は確認済みの内容と一致しません")
    return data


def validate(data):
    """Return only reviewed, well-formed records. Raise ValueError on any failure."""
    return _validated(data, _register(), require_review=True)


def load(path=None):
    """Load a public input file, failing closed on malformed or unreviewed rows."""
    return validate(_read(CASES if path is None else path))


def main():
    parser = argparse.ArgumentParser(description="公開用議決事例のオフライン検証")
    parser.add_argument("path", type=Path, nargs="?", default=CASES)
    parser.add_argument("--review-diff", action="store_true",
                        help="形式を点検し、新規・変更候補の照合値のみ表示。登録や出力ファイルの変更はしません")
    args = parser.parse_args()
    try:
        if args.review_diff:
            register = _register()
            for row in _validated(_read(args.path), register, require_review=False):
                key, digest = _key(row), _digest(row)
                if register[row["code"]]["records"].get(key) != digest:
                    print(row["code"], key, digest)
        else:
            data = load(args.path)
            print(f"公開用の事例 {len(data)} 件、{len({x['code'] for x in data})} 団体を照合しました。")
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(f"検証失敗 {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
