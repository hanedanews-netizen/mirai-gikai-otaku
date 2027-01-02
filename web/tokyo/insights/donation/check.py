"""同梱の数値・年度・出典列・対象範囲をオフラインで検証する。"""
from pathlib import Path
from datetime import datetime
from hashlib import sha256
import json
import re
import sys

HERE = Path(__file__).resolve().parent
URLS = {
    "index": "https://www.soumu.go.jp/main_sosiki/jichi_zeisei/czaisei/czaisei_seido/furusato/archive/",
    "receipt": "https://www.soumu.go.jp/main_content/001084989.xlsx",
    "tax": "https://www.soumu.go.jp/main_content/001085012.xlsx",
}
COLUMNS = {"receipt": dict(code="A", received="E", cost="R", portal="Y", proxy="K"),
           "tax": dict(code="A", deduction="BE")}
HASH = {"receipt": "e6299d05a172f00472971f1684f250cb38da4fd596408f03f333a0c1bc5452e2",
        "tax": "157ec580017313a607c34bd46899b77c9136485865548ded2ee7a3b6bed90b5b"}
TOTAL = dict(received=1331428336499, cost=638213754459, portal=243325824203, proxy=105655632,
             deduction=623304362287)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(data, sources):
    for k, url in URLS.items():
        info = sources[k]
        require(info["url"] == url and re.fullmatch("[0-9a-f]{64}", info["sha256"]), k+" 原典不一致")
        require(datetime.fromisoformat(info["retrievedAt"]).tzinfo is not None, k+" 時差不明")
        if k != "index":
            require(info["columns"] == COLUMNS[k] and info["sha256"] == HASH[k] and info["unit"] == "円",
                    k+" 原本ハッシュ・単位・列を再確認")
    a, b = sources["receipt"], sources["tax"]
    require(a["sheet"] == "Sheet1" and a["fiscalYear"] == 2025 and a["start"] == "2025-04-01"
            and a["end"] == "2026-03-31" and a["basis"] == "決算見込", "対象年度・表の不一致")
    require(b["sheet"] == "集計表" and b["fiscalYear"] == 2026 and b["asOf"] == "2026-06-01"
            and "推計" in b["basis"], "控除年度・基準日不一致")
    require(len(data) == 1788, "受入の団体数不一致")
    require({c for c in data if c.endswith("000")} == {f"{i:02}000" for i in range(1,48)}, "都道府県コード不一致")
    for c, x in data.items():
        require(re.fullmatch("[0-9]{5}", c) and 1 <= int(c[:2]) <= 47, f"団体コード不正 {c}")
        for field in ("received", "cost", "portal", "proxy", "row"):
            require(type(x[field]) is int and x[field] >= 0, f"{c} {field} は非負の整数")
        require(x["proxy"] <= x["received"] and x["portal"] <= x["cost"], c+" 内数超過")
        if c.endswith("000"):
            require(x["taxRow"] is None and x["deduction"] is None, c+" 控除対象外")
        else:
            require(type(x["taxRow"]) is int and type(x["deduction"]) is int and x["deduction"] >= 0,
                    c+" 控除データ欠損")
            require(x["taxRow"] == x["row"] + 4, c+" 参照行不一致")
    require([data[c]["row"] for c in sorted(data)] == list(range(14,1802)), "受入行の重複・順序不一致")
    require(sum(x["proxy"] > 0 for x in data.values()) == 69, "代理受入件数が不一致")
    for key, total in TOTAL.items():
        require(sum(v[key] for v in data.values() if v[key] is not None) == total, key+" の再集計値が不一致")


def load(folder=HERE):
    data = json.loads((folder/"data.json").read_bytes())
    src = json.loads((folder/"sources.json").read_bytes())
    validate(data, src)
    require(sha256((folder/"data.json").read_bytes()).hexdigest() ==
            "df60c6111fc6377aa84c8c8982acad22c4ff568ec295276d9df31d6729132cf0", "配布データの照合値が異なります")
    return data


if __name__ == "__main__":
    try:
        rows = load(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
    except (ValueError, KeyError, TypeError, OSError) as e:
        sys.exit(f"照合失敗 {e}")
    print(f"受入・募集費用 {len(rows)}団体。市町村民税控除 {sum(x['taxRow'] is not None for x in rows.values())}市区町村。")
