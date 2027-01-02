#!/usr/bin/env python3
"""総務省の令和5・6年度決算状況調から議会費、歳出総額、人口を集計。"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import sys
import time
import unicodedata
from urllib.parse import urlparse
from urllib.request import urlopen

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
JST = timezone(timedelta(hours=9))
YEARS = ("2023", "2024")
FEE, PREF, CITY, TOWN = "目的別歳出内訳", "都道府県別", "都市別", "町村別"
COUNTS = {"都道府県": 47, "市": 792, "特別区": 23, "町": 743, "村": 183}
PREFECTURES = (
    "北海道 青森県 岩手県 宮城県 秋田県 山形県 福島県 茨城県 栃木県 群馬県 埼玉県 千葉県 東京都 神奈川県 "
    "新潟県 富山県 石川県 福井県 山梨県 長野県 岐阜県 静岡県 愛知県 三重県 滋賀県 京都府 大阪府 "
    "兵庫県 奈良県 和歌山県 鳥取県 島根県 岡山県 広島県 山口県 徳島県 香川県 愛媛県 高知県 "
    "福岡県 佐賀県 長崎県 熊本県 大分県 宮崎県 鹿児島県 沖縄県"
).split()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def normal(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", "" if value is None else str(value)))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)


def write_json(path, data, compact=False):
    text = json.dumps(data, ensure_ascii=False, allow_nan=False,
                      indent=None if compact else 2,
                      separators=(",", ":") if compact else None)
    write_atomic(path, (text + "\n").encode("utf-8"))


def urls(uid):
    src = MANIFEST[uid]
    roman = "todohuken" if src["scope"] == PREF else "shichouson"
    era = src["year"] - 2018
    index = f"https://www.soumu.go.jp/iken/zaisei/r{era:02d}_{roman}.html"
    return index, f"https://www.soumu.go.jp/main_content/{uid}.xlsx", index.rsplit("/", 1)[-1]


def check_index(raw, uid):
    src = MANIFEST[uid]
    year = src["year"] - 2018
    label = "都道府県決算状況調" if src["scope"] == PREF else "市町村別決算状況調"
    title = f"令和{year}年度{label}"
    for enc in ("cp932", "utf-8"):
        text = normal(raw.decode(enc, errors="replace"))
        if title in text and f'/main_content/{uid}.xlsx' in text:
            return
    raise ValueError(f"{uid}: 年度・対象・Excelリンクの不一致 ({title})")


def get_official(url):
    with urlopen(url, timeout=40) as resp:
        page = urlparse(resp.geturl())
        require(page.scheme == "https" and page.hostname == "www.soumu.go.jp",
                "総務省公式サイト以外へ転送されました")
        payload = resp.read(10_000_001)
        require(0 < len(payload) <= 10_000_000, "取得サイズの異常")
    acquired = datetime.now(JST).isoformat(timespec="seconds")
    time.sleep(0.45)
    return payload, acquired


def download(folder):
    """固定した12件と索引4件を順次収集。変更されたExcelを自動では採用しない。"""
    receipts = {}
    for uid, src in MANIFEST.items():
        index, url, index_name = urls(uid)
        page = folder / index_name
        if index_name not in receipts:
            raw, ts = get_official(index)
            check_index(raw, uid)
            write_atomic(page, raw)
            receipts[index_name] = dict(url=index, sha256=digest(raw), retrievedAt=ts)
        check_index(page.read_bytes(), uid)
        raw, ts = get_official(url)
        require(digest(raw) == src["sha256"], f"{uid}: 配布ファイルが変更されました。要再検証。")
        receipts[uid] = dict(url=url, sha256=digest(raw), retrievedAt=ts)
        write_atomic(folder / f"{uid}.xlsx", raw)
        write_json(folder / "receipts.json", receipts)
        print(ts, uid, "照合済み", file=sys.stderr, flush=True)
    return receipts


# 目的別の大項目を合算。明細・小計・参考欄は加算しない。
MUNICIPAL_COLUMNS = "Q R Y AE AJ AK AL AR AS BE BF BQ CM CN CO CP CQ"
PREF_COLUMNS = "C D N T AB AG AM AQ BC BD BE BQ CM CN CQ CR CS CT CU CV CW CX CY CZ DA DB"


def value(row, column):
    return row[column_index_from_string(column) - 1]


def number(raw, where):
    if raw is None or (isinstance(raw, str) and normal(raw) in ("", "-", "―", "...")):
        return None
    require(type(raw) is int, f"{where}: 整数以外 {raw!r}")
    return raw


def municipal_id(raw, name, scope, group):
    digits = str(raw).strip()
    require(re.fullmatch(r"[0-9]{6}", digits), f"団体コードの形式異常 {raw!r}")
    code = digits[:5]
    weighted = sum((6 - i) * int(digit) for i, digit in enumerate(code))
    require((11 - weighted % 11) % 10 == int(digits[-1]), f"コードの検査数字不一致 {digits}")
    require(1 <= int(code[:2]) <= 47 and code[2:] != "000", f"団体コード範囲外 {digits}")
    expected = PREFECTURES[int(code[:2]) - 1]
    require(group == expected, f"{digits}: 都道府県見出し {group} と {expected} が不一致")
    require(name and name[-1] in ("市区" if scope == CITY else "町村"), f"{digits}: 団体名 {name}")
    kind = "特別区" if name.endswith("区") else name[-1]
    require(kind != "特別区" or 13101 <= int(code) <= 13123, f"特別区のコード異常 {digits}")
    return code, kind


def headers(rows, src, uid):
    pref, fee = src["scope"] == PREF, src["table"] == FEE
    def cell(row, col):
        return normal(value(rows[row - 1], col))
    def expect(row, col, term):
        require(cell(row, col) == term, f"{uid}: 見出し {col}{row} は {term} のはずです")
    unit_row = 2 if pref else 8 if fee else 9
    require(any(normal(x) == "(単位千円)" for x in rows[unit_row - 1]), f"{uid}: 単位は千円か要確認")
    if pref and fee:
        expect(1, "A", "第5表目的別歳出内訳")
        expect(2, "A", "5-2都道府県別内訳")
        expect(4, "B", "歳出総額")
        expect(4, "C", "議会費")
    elif pref:
        expect(2, "A", "1-1決算状況")
        expect(3, "B", f'令和{src["year"] - 2018}年度')
        expect(5, "C", "歳出")
    else:
        title = "(1)都市別" if src["scope"] == CITY else "(2)町村別"
        expect(7 if fee else 8, "O", title + ("ウ目的別歳出内訳" if fee else "ア概況"))
        expect(9 if fee else 10, "O", "団体コード")
        expect(9 if fee else 10, "P", "団体名")
        if fee:
            expect(10, "Q", "議会費")
        else:
            expect(10, "AO", "歳出総額")
            expect(10, "Q", "住民基本台帳登載人口")
            expect(14, "Q", f'(令{src["year"] - 2017}.1.1現在)')
            expect(15, "Q", "(人)")


def parse_sheet(sheet, uid):
    src = MANIFEST[uid]
    pref, fee = src["scope"] == PREF, src["table"] == FEE
    first = (6 if fee else 7) if pref else 16
    it = iter(sheet.values)
    headers([next(it) for _ in range(first - 1)], src, uid)
    columns = PREF_COLUMNS if pref else MUNICIPAL_COLUMNS
    if pref and src["year"] == 2023:
        columns += " DC"
    group, data = None, {}
    # 合計欄は照合値にだけ使用する。
    check_total = "C" if pref else ("Q" if fee else "AO")
    national = None
    for j, row in enumerate(it, first):
        if pref:
            name = normal(value(row, "A"))
            idx = j - first
            if idx >= len(PREFECTURES):
                if name == "合計":
                    national = value(row, check_total)
                continue
            require(PREFECTURES[idx] == name, f"{uid}: 都道府県の順序異常 {j} {name}")
            code, kind = f"{idx+1:02}000", "都道府県"
        else:
            name = normal(value(row, "P"))
            raw = value(row, "O")
            if raw in (None, ""):
                if name in PREFECTURES:
                    group = name
                elif name == "全国計":
                    national = value(row, check_total)
                continue
            code, kind = municipal_id(raw, name, src["scope"], group)
        require(code not in data, f"{uid}: 団体重複 {code}")
        rec = {"name": name, "type": kind}
        if fee:
            col = "C" if pref else "Q"
            rec.update(fee=number(value(row, col), uid + ":" + col + str(j)),
                       feeSource=uid, feeCell=f"{col}{j}")
            components = [number(value(row, c), f"{uid}:{c}{j}") for c in columns.split()]
            # 内訳の「-」は合計に寄与しない。個別の公開値を 0 に変換しない。
            rec["_sum"] = sum(x for x in components if x is not None)
        if pref or not fee:
            col = ("B" if fee else "C") if pref else "AO"
            rec.update(total=number(value(row, col), f"{uid}:{col}{j}"),
                       totalSource=uid, totalCell=f"{col}{j}",
                       population=None if pref else number(value(row, "Q"), f"{uid}:Q{j}"),
                       populationCell=None if pref else f"Q{j}")
        data[code] = rec
    count = {PREF: 47, CITY: 815, TOWN: 926}[src["scope"]]
    require(len(data) == count, f"{uid}: 団体数 {len(data)} / {count}")
    numbers = [rec["fee" if fee else "total"] for rec in data.values()]
    if None not in numbers:
        require(sum(numbers) == national, f"{uid}: 全国計 {national} と合計 {sum(numbers)} が不一致")
    return data


def load_source(folder, uid, receipts):
    from io import BytesIO
    src = MANIFEST[uid]
    index, url, index_name = urls(uid)
    raw_index = (folder / index_name).read_bytes()
    check_index(raw_index, uid)
    xlsx = folder / f"{uid}.xlsx"
    raw = xlsx.read_bytes()
    require(digest(raw) == src["sha256"], f"{uid}: ExcelのSHA-256不一致")
    receipt = receipts.get(uid)
    index_receipt = receipts.get(index_name)
    if receipts:
        for entry, link, blob in ((receipt, url, raw), (index_receipt, index, raw_index)):
            require(entry and entry["url"] == link and entry["sha256"] == digest(blob),
                    f"{uid}: 取得記録がないかURL・SHA-256が不一致")
            require(datetime.fromisoformat(entry["retrievedAt"]).tzinfo is not None,
                    f"{uid}: 取得日時には時差が必要です")
    book = load_workbook(BytesIO(raw), data_only=True, read_only=True)
    try:
        sheet = book.worksheets[0]
        data = parse_sheet(sheet, uid)
        meta = dict(url=url, index=index, sheet=sheet.title, year=src["year"],
                    scope=src["scope"], table=src["table"], rows=len(data),
                    sha256=digest(raw), indexSha256=digest(raw_index),
                    retrievedAt=receipt["retrievedAt"] if receipt else None,
                    indexRetrievedAt=index_receipt["retrievedAt"] if index_receipt else None,
                    amountUnit="千円")
        if src["table"] == "概況":
            meta.update(populationAsOf=f'{src["year"]+1}-01-01',
                        populationUnit="人", populationBasis="住民基本台帳登載人口")
        return data, meta
    finally:
        book.close()


def join_rows(code, fee, summary):
    """同じ年度・団体を突き合わせる。自治体名だけで結合しない。"""
    require((fee["name"], fee["type"]) == (summary["name"], summary["type"]),
            f"{code}: 概況と目的別歳出の団体名・種類が不一致")
    f, amount, people = fee["fee"], summary["total"], summary["population"]
    require(f is not None and amount is not None and 0 <= f <= amount and amount > 0,
            f"{code}: 議会費・歳出総額に欠損または異常")
    require(fee["_sum"] == amount, f"{code}: 目的別歳出合計 {fee['_sum']} と総額 {amount} が不一致")
    pref = fee["type"] == "都道府県"
    total = fee if pref else summary
    if pref:
        require(fee["total"] == amount, f"{code}: 都道府県決算状況の総額と不一致")
        require(people is None, f"{code}: 都道府県の人口出典は対象外")
    else:
        require(people is not None and people > 0, f"{code}: 人口に欠損または異常")
    row = dict(fee=f, total=amount, population=people,
               feeSource=fee["feeSource"], feeCell=fee["feeCell"],
               totalSource=total["totalSource"], totalCell=total["totalCell"],
               populationCell=summary["populationCell"])
    if pref:
        row.update(checkSource=summary["totalSource"], checkCell=summary["totalCell"])
    return row


def build(folder, receipts=None):
    tables, sources, finance = {}, {}, {}
    for uid, spec in MANIFEST.items():
        data, sources[uid] = load_source(folder, uid, receipts or {})
        tag = (str(spec["year"]), spec["scope"], spec["table"])
        require(tag not in tables, f"{tag}: 配布ファイル重複")
        tables[tag] = data
    for year in YEARS:
        for scope in (PREF, CITY, TOWN):
            fees = tables[year, scope, FEE]
            summaries = tables[year, scope, "決算状況" if scope == PREF else "概況"]
            require(fees.keys() == summaries.keys(), f"{year} {scope}: 2資料の団体集合が不一致")
            for c, fee in fees.items():
                identity = dict(name=fee["name"], prefecture=PREFECTURES[int(c[:2]) - 1],
                                type=fee["type"])
                record = finance.setdefault(c, identity.copy())
                require(all(record[k] == val for k, val in identity.items()), f"{c}: 年をまたぐ団体名変更")
                require(year not in record, f"{c}: {year}年度重複")
                record[year] = join_rows(c, fee, summaries[c])
    require(Counter(r["type"] for r in finance.values()) == COUNTS, "全体の団体構成不一致")
    require(all(all(y in r for y in YEARS) for r in finance.values()), "年度欠損")
    return dict(sorted(finance.items())), sources


def check_public_data(data, sources):
    """配布版の収録値、セル、原本照合用ハッシュと再集計結果を比較する。"""
    published = json.loads((HERE / "finance.json").read_text(encoding="utf-8"))
    expected = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
    require(data == published, "再集計値または出典セルと配布版が不一致")
    require(sources.keys() == expected.keys(), "配布原本の一覧が不一致")
    for uid, meta in sources.items():
        for field in ("url", "index", "sheet", "year", "scope", "table", "rows",
                      "sha256", "amountUnit", "populationBasis", "populationUnit", "populationAsOf"):
            require(expected[uid].get(field) == meta.get(field), f"{uid} の {field} が配布版と不一致")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("raw"), help="原本の保存先（既定 raw）")
    parser.add_argument("--output-dir", type=Path, default=Path("rebuilt"), help="再集計の出力先（既定 rebuilt）")
    parser.add_argument("--download", action="store_true", help="総務省から原本を取得")
    parser.add_argument("--verify", action="store_true", help="同梱の数値・出典セル・Excelハッシュと比較")
    args = parser.parse_args()
    if args.download:
        receipts = download(args.input_dir)
    else:
        path = args.input_dir / "receipts.json"
        receipts = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data, sources = build(args.input_dir, receipts)
    report = dict(verifiedAt=datetime.now(JST).isoformat(timespec="seconds"),
                  years=list(YEARS), councils=len(data), counts=COUNTS,
                  sourceCount=len(sources), retrievedAtCount=sum(bool(s["retrievedAt"]) for s in sources.values()),
                  matchedExpenseSums=len(data) * len(YEARS),
                  prefectureTotalsCrossChecked=COUNTS["都道府県"] * len(YEARS),
                  units=dict(fee="千円", total="千円", population="人"),
                  missingPopulationPerYear={year:sum(r[year]["population"] is None for r in data.values())
                                            for year in YEARS},
                  populationNote="都道府県は概況の対象外。人口と人口セルはnull。")
    if args.verify:
        check_public_data(data, sources)
        report["matchedPublishedCouncils"] = len(data)
    write_json(args.output_dir / "sources.json", sources)
    write_json(args.output_dir / "finance.json", data, compact=True)
    report["sha256"] = {name: digest((args.output_dir / name).read_bytes())
                        for name in ("finance.json", "sources.json")}
    write_json(args.output_dir / "validation.json", report)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
