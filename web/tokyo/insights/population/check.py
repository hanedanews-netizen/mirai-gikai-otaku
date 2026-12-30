"""Offline invariants for the official 2023 IPSS regional projection release."""
import argparse
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "https://www.ipss.go.jp/pp-shicyoson/j/shicyoson23/"
TABLES = {
    "total": ("kekkahyo1.xlsx", "結果表1", "総人口", "0497212ecdb5d2e0310485e0fad722ab11a4c7d17dc40bf727d40cbb9e948050"),
    "young": ("kekkahyo2_1.xlsx", "結果表2-1", "0～14歳人口", "596f10796a30f3239d89c1ea3a45af63531b67add1ef2122aaf7c4bd0fe87bd9"),
    "older": ("kekkahyo2_4.xlsx", "結果表2-4", "75歳以上人口", "888e446586b968be662e99b4ad1f0693320486e2f26c50f101345c3807f65a5c"),
}
YEARS = [2020, 2040, 2050]
COLUMNS = ["E", "I", "K"]
PREFECTURES = {f"{n:02}000" for n in range(1, 48)}
HAMADORI = {
    "07204": "いわき市", "07209": "相馬市", "07212": "南相馬市",
    "07541": "広野町", "07542": "楢葉町", "07543": "富岡町",
    "07544": "川内村", "07545": "大熊町", "07546": "双葉町",
    "07547": "浪江町", "07548": "葛尾村", "07561": "新地町", "07564": "飯舘村",
}
REGIONAL = "07999"
NATIONAL = {
    "total": [126146099, 112837404, 104686386],
    "young": [15031602, 11419046, 10406125],
    "older": [18601808, 22274970, 24331533],
}
# This digest also protects pairwise swaps of two towns in the same prefecture.
RELEASE_DIGEST = "c81900dcb0e9da33c628c73493449181a50da1520f3577da3327a74098cb41a0"


def need(test, message):
    if not test:
        raise ValueError(message)


def distinct(pairs):
    result = {}
    for k, v in pairs:
        need(k not in result, f"キー重複 {k}")
        result[k] = v
    return result


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=distinct)


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def check_sources(sources):
    need(set(sources) == set(TABLES), "原典の組み合わせが不正")
    for k, (filename, title, group, sha) in TABLES.items():
        src = sources[k]
        need(src["url"] == BASE + "2gaiyo_hyo/" + filename, f"{k} 原典URLが不一致")
        need(src["index"] == BASE + "t-page.asp" and src["sha256"] == sha, f"{k} 原典の版が不一致")
        need(src["sheet"] == "Sheet1" and src["columns"] == COLUMNS and src["years"] == YEARS, f"{k} 原表列が不一致")
        need(src["label"] == group and src["table"] == title and src["unit"] == "人", f"{k} 表の定義が不一致")
        need(src["publisher"] == "国立社会保障・人口問題研究所" and
             src["edition"] == "日本の地域別将来推計人口（令和5年推計）" and
             src["retrieved"] == "2026-12-30", f"{k} 出典情報が不一致")


def verify(data, region, roster=None):
    need(isinstance(data, dict) and len(data) == 1788, "議会数は1,788件")
    need(all(re.fullmatch(r"[0-9]{5}", c) and c[:2]+"000" in PREFECTURES for c in data), "議会コードが不正")
    need(PREFECTURES <= data.keys() and REGIONAL not in data, "都道府県または地域の扱いが不正")
    need({c for c, r in data.items() if r is None} == set(HAMADORI), "個別推計なしの13市町村が不一致")
    if roster is not None:
        need(set(data) == set(roster), "全国議会一覧とコード集合が不一致")
    need(region["code"] == REGIONAL and region["name"] == "福島県浜通り地域"
         and region["members"] == list(HAMADORI) and region["row"] == 421, "浜通り地域の定義が不一致")
    rows = set()
    for c, record in list(data.items()) + [(REGIONAL, region)]:
        if record is None:
            continue
        keys = set(TABLES) | {"row"}
        if c == REGIONAL:
            keys |= {"members", "name", "code"}
        need(isinstance(record, dict) and set(record) == keys, f"{c} 人口の項目が不一致")
        i = record["row"]
        need(type(i) is int and 6 <= i <= 1956 and i not in rows, f"{c} 原表行の重複・範囲外")
        rows.add(i)
        for k in TABLES:
            values = record[k]
            need(isinstance(values, list) and len(values) == 3 and
                 all(type(v) is int and v >= 0 for v in values), f"{c} {k} 人数が不正")
        need(all(t >= y + o and t > 0 for t, y, o in
                 zip(record["total"], record["young"], record["older"])), f"{c} 年齢区分と総数が矛盾")
    municipalities = {c: r for c, r in data.items() if r is not None and c not in PREFECTURES}
    need(len(municipalities) == 1728, "個別推計ありの市区町村数が不一致")
    for k in TABLES:
        for j, year in enumerate(YEARS):
            sums = dict.fromkeys(PREFECTURES, 0)
            for c, r in municipalities.items():
                sums[c[:2] + "000"] += r[k][j]
            sums["07000"] += region[k][j]
            for p, pop in sums.items():
                need(pop == data[p][k][j], f"{p} {k} {year}年 自治体合計と県値が不一致")
            need(sum(sums.values()) == NATIONAL[k][j], f"{k} {year}年 全国合計が不一致")
    need(hashlib.sha256(encode(data)).hexdigest() == RELEASE_DIGEST, "議会ごとの値・行番号が検証済み版と不一致")
    both = [sum(r["young"][j] < r["young"][0] and r["older"][j] > r["older"][0]
                for r in municipalities.values()) for j in (1, 2)]
    return {"councils": len(data), "individual": len(rows)-1, "noIndividualProjection": len(HAMADORI),
            "municipalities": len(municipalities), "fewerYoungAndMoreOlder2040": both[0],
            "fewerYoungAndMoreOlder2050": both[1]}


def roster_path(explicit=None):
    if explicit is not None:
        return Path(explicit)
    parent = HERE.parent.parent / "councils.json"
    return parent if parent.is_file() else None


def check(roster=None):
    check_sources(read(HERE / "sources.json"))
    path = roster_path(roster)
    result = verify(read(HERE / "data.json"), read(HERE / "hamadori.json"),
                    read(path) if path is not None else None)
    result["rosterChecked"] = path is not None
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="人口の原典情報、全国コード、地域合計と件数を検証")
    parser.add_argument("--roster", type=Path)
    try:
        print(json.dumps(check(parser.parse_args().roster), ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise SystemExit(f"検証失敗　{error}") from None
