#!/usr/bin/env python3
"""配布した議会費・議決事例・議会名簿をオフラインで照合する。標準ライブラリのみ。"""
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import unicodedata

sys.dont_write_bytecode = True
if __package__:
    from .evidence import validate
else:
    from evidence import validate

HERE = Path(__file__).resolve().parent
YEARS = ("2023", "2024")
KINDS = {"都道府県": 47, "市": 792, "特別区": 23, "町": 743, "村": 183}
# 配布原本の分類ごとの検算値。議会費と歳出総額は千円、住民基本台帳登載人口は人。
TOTALS = {
    ("2023", "都道府県別"): (77191594, 56647302980, None),
    ("2023", "都市別"): (259198580, 58748592152, 114565923),
    ("2023", "町村別"): (71178629, 7611832407, 10319252),
    ("2024", "都道府県別"): (79099755, 57923212524, None),
    ("2024", "都市別"): (262751769, 61157309360, 114139458),
    ("2024", "町村別"): (72534540, 7951913768, 10191232),
}


def require(ok, error):
    if not ok:
        raise ValueError(error)


def unique(pairs):
    obj = dict(pairs)
    require(len(pairs) == len(obj), "JSONに重複キーあり")
    return obj


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def name(s):
    return unicodedata.normalize("NFKC", s).replace("ヶ", "ケ").replace("檮", "梼")


def metadata(folder):
    report = read(folder / "validation.json")
    require(report["counts"] == KINDS and report["years"] == list(YEARS)
            and report["councils"] == 1788 and report["sourceCount"] == 12, "件数または年度が不一致")
    require(report["units"] == {"fee": "千円", "total": "千円", "population": "人"}, "集計単位が不一致")
    for filename in ("finance.json", "sources.json"):
        require(sha256((folder / filename).read_bytes()).hexdigest() == report["sha256"][filename],
                f"{filename} のSHA-256不一致")
    sources, manifest = read(folder / "sources.json"), read(folder / "manifest.json")
    require(sources.keys() == manifest.keys() and len(sources) == 12, "原典一覧の不一致")
    for uid, src in sources.items():
        key = f"原典 {uid}"
        require(re.fullmatch(r"[0-9]{9}", uid) and src["url"] == f"https://www.soumu.go.jp/main_content/{uid}.xlsx", key + " URL異常")
        yr = src["year"]
        part = "todohuken" if src["scope"] == "都道府県別" else "shichouson"
        require(src["index"] == f"https://www.soumu.go.jp/iken/zaisei/r{yr-2018:02d}_{part}.html", key + " 掲載元不一致")
        require(all(manifest[uid][field] == src[field] for field in ("year","scope","table","sha256"))
                and re.fullmatch("[0-9a-f]{64}", src["sha256"])
                and re.fullmatch("[0-9a-f]{64}", src["indexSha256"]), key + " 出典・照合値不一致")
        require(src["sheet"] and src["amountUnit"] == "千円", key + " シート名・金額単位不正")
        for field in ("retrievedAt", "indexRetrievedAt"):
            require(datetime.fromisoformat(src[field]).tzinfo is not None, key + " 取得時刻不正")
        if src["table"] == "概況":
            require(src["populationAsOf"] == f"{yr+1}-01-01" and src["populationUnit"] == "人"
                    and src["populationBasis"] == "住民基本台帳登載人口", key + " 人口基準不一致")
    return sources


def annual(code, year, row, scope, sources, cells):
    tag = f"{code} {year}年度"
    pref = scope == "都道府県別"
    fee, total, pop = (row[k] for k in ("fee", "total", "population"))
    require(type(fee) is int and type(total) is int and 0 <= fee <= total and total > 0, tag + " 金額不正")
    if pref:
        require(pop is None and row["populationCell"] is None, tag + " 都道府県人口の扱いが不正")
    else:
        require(type(pop) is int and pop > 0, tag + " 人口不正")
    def cell(prefix, table, col):
        uid = row[prefix + "Source"]
        src = sources[uid]
        location = row[prefix + "Cell"]
        require((src["year"], src["scope"], src["table"]) == (int(year), scope, table),
                tag + " " + prefix + " の出典区分不一致")
        require(re.fullmatch(col + r"[1-9][0-9]*", location) and location not in cells[uid],
                tag + " セル位置不正または重複 " + location)
        cells[uid].add(location)
        return int(location[len(col):])
    line = cell("fee", "目的別歳出内訳", "C" if pref else "Q")
    if pref:
        require(line == int(code[:2]) + 5 and cell("total", "目的別歳出内訳", "B") == line
                and cell("check", "決算状況", "C") == line + 1, tag + " 都道府県参照行不一致")
    else:
        require(line >= 17 and cell("total", "概況", "AO") == line
                and row["populationCell"] == f"Q{line}", tag + " 市区町村参照行不一致")
    return fee, total, pop


def check():
    regions, councils = (read(HERE.parent / f) for f in ("regions.json", "councils.json"))
    require(set(regions) == {f"{i:02}" for i in range(1, 48)}, "都道府県一覧の不一致")
    sources = metadata(HERE / "finance")
    data = read(HERE / "finance" / "finance.json")
    require(data.keys() == councils.keys() and len(data) == 1788, "議会コード集合が不一致")
    require(Counter(v["type"] for v in data.values()) == KINDS, "団体種別件数不一致")
    sums = defaultdict(list)
    cells = defaultdict(set)
    for code, rec in data.items():
        require(re.fullmatch("[0-9]{5}", code) and code[:2] in regions, f"団体コード不正 {code}")
        ward = read(HERE.parent / code / "ward.json")
        title = name(rec["name"])
        require(code == ward["code"] and title == name(ward["name"])
                and rec["prefecture"] == regions[code[:2]], f"{code} 名称・都道府県不一致")
        kind = rec["type"]
        if code.endswith("000"):
            require(kind == "都道府県" and title == rec["prefecture"], code + " 都道府県名不一致")
            scope = "都道府県別"
        else:
            expect = "特別区" if 13101 <= int(code) <= 13123 else title[-1]
            require(kind == expect, code + " 団体区分不一致")
            scope = "都市別" if kind in ("市", "特別区") else "町村別"
        for year in YEARS:
            sums[year, scope].append(annual(code, year, rec[year], scope, sources, cells))
    for key, expected in TOTALS.items():
        actual = tuple(None if all(v is None for v in vals) else sum(vals) for vals in zip(*sums[key]))
        require(actual == expected, f"{key} 議会費・歳出総額・人口の合計が不一致")
    for uid, src in sources.items():
        factor = 2 if src["scope"] == "都道府県別" and src["table"] == "目的別歳出内訳" else 1
        require(len(cells[uid]) == factor * src["rows"], uid + " 出典の行数不一致")
    cases = validate.load()
    require(len(cases) == sum(len(c["records"]) for c in read(validate.REGISTER).values()), "議決事例の件数不一致")
    for row in cases:
        c = row["code"]
        require(c in data and name(row["name"]) == name(data[c]["name"]), c + " 議決事例と名簿の名称不一致")
    print(f"照合完了　{len(regions)}都道府県・{len(data):,}団体、2年度、原典{len(sources)}件、議決事例{len(cases)}件")


if __name__ == "__main__":
    try:
        check()
    except (ValueError, KeyError, TypeError, OSError, IndexError) as exc:
        sys.exit(f"照合失敗　{exc}")
