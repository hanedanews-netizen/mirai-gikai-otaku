"""総務省ふるさと納税現況調査、2026年度公表分の取得と再集計。"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen
import argparse
import json
import time
import re

if __package__:
    from .check import URLS, COLUMNS, HASH, validate, require
else:
    from check import URLS, COLUMNS, HASH, validate, require

FILES = {"index": "index.html", "receipt": "001084989.xlsx", "tax": "001085012.xlsx"}
HERE = Path(__file__).resolve().parent


def save(path, obj, compact=False):
    text = json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=None if compact else 2,
                      separators=(",", ":") if compact else None)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text + "\n", encoding="utf-8")
    tmp.replace(path)


def fetch(raw):
    raw.mkdir(parents=True, exist_ok=True)
    meta = {}
    for key, url in URLS.items():
        with urlopen(url, timeout=50) as r:
            require(r.geturl() == url, "転送先の確認が必要です")
            blob = r.read(10000001)
        require(0 < len(blob) <= 10000000, f"{key} サイズ異常")
        meta[key] = dict(url=url, sha256=sha256(blob).hexdigest(),
                         retrievedAt=datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds"))
        (raw / FILES[key]).write_bytes(blob)
        time.sleep(0.5)
    save(raw / "receipts.json", meta)


def decimal(x):
    require(type(x) in (float, int) and x >= 0, f"金額が空欄または不正 {x!r}")
    return Decimal(str(x))


def yen(x):
    return int(decimal(x).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def code(raw):
    text = str(raw).zfill(6)
    require(re.fullmatch(r"[0-9]{6}", text), f"不正な団体コード {raw!r}")
    weighted = sum(int(d) * (6-i) for i, d in enumerate(text[:5]))
    require((11 - weighted % 11) % 10 == int(text[-1]), f"検査数字不一致 {text}")
    return text[:5]


def tables(receipt, tax, ledger):
    official = {}
    for raw, pref, city, *_ in ledger.iter_rows(min_row=2, values_only=True):
        c = code(raw)
        require(c not in official and pref and (city or c.endswith("000")), f"団体名簿の異常 {c}")
        official[c] = (pref, city or None)
    require(len(official) == 1788, "団体名簿件数不一致")
    values = {}
    rows = receipt.iter_rows(values_only=True, max_col=25)
    head = [next(rows) for _ in range(13)]
    require("決算見込" in head[2][0] and "令和７年度" in head[2][0] and "金額：円" in head[5][0]
            and head[12][4] == "金額" and "代理受入" in head[11][9]
            and head[11][17] == head[11][24] == "合計" and "ポータル" in head[8][18],
            "受入表の年度・単位・列を再確認")
    for i, r in enumerate(rows, 14):
        c = code(r[0])
        require(c not in values and official[c] == (r[1], r[2] or None), f"受入表{i}行の名寄せ不一致 {c}")
        for end in (17, 24):
            subtotal = sum(decimal(v) for v in r[end-6:end] if v is not None)
            require(abs(subtotal - decimal(r[end])) <= Decimal("0.5"), f"内訳不一致 {c} {i}行")
        values[c] = dict(received=yen(r[4]), cost=yen(r[17]), portal=yen(r[24]), proxy=yen(r[10]),
                         deduction=None, row=i, taxRow=None)
    require(values.keys() == official.keys(), "受入表の対象不一致")
    rows = tax.iter_rows(max_row=1807, max_col=57, values_only=True)
    h = [next(rows) for _ in range(18)]
    require("令和８年度課税" in h[1][0] and "６月１日" in h[2][0] and h[13][54] == "市町村民税"
            and "推計" in h[15][56] and "控除額" in h[15][56] and "円" in h[15][56], "控除表の列を再確認")
    unrounded = Decimal(0)
    national = None
    for j, r in enumerate(rows, 19):
        if r[0] is None:
            if r[1] == "総計":
                national = decimal(r[56])
            continue
        c = code(r[0])
        require(official[c] == (r[1], r[2]) and not c.endswith("000") and values[c]["taxRow"] is None,
                f"控除表{j}行の名寄せ不一致 {c}")
        unrounded += decimal(r[56])
        values[c].update(deduction=yen(r[56]), taxRow=j)
    require(national is not None and abs(national-unrounded) < Decimal("0.01"), "控除総計の不一致")
    return values


def build(raw):
    from openpyxl import load_workbook
    src = json.loads((raw / "receipts.json").read_text(encoding="utf-8"))
    for k, fn in FILES.items():
        require(sha256((raw/fn).read_bytes()).hexdigest() == src[k]["sha256"], f"{fn} 取得記録不一致")
        require(src[k]["url"] == URLS[k], f"{fn} 出典URL不一致")
        if k in HASH:
            require(src[k]["sha256"] == HASH[k], f"{fn} 原本の更新を確認してください")
    idx = (raw / FILES["index"]).read_bytes()
    require(all(FILES[x].encode() in idx for x in COLUMNS), "総務省の対象リンクが変わりました")
    a, b = [load_workbook(raw/FILES[key], read_only=True, data_only=True) for key in ("receipt", "tax")]
    try:
        data = tables(a["Sheet1"], b["集計表"], b["全国地方公共団体コード"])
    finally:
        a.close()
        b.close()
    src["receipt"].update(sheet="Sheet1", columns=COLUMNS["receipt"], fiscalYear=2025,
                          start="2025-04-01", end="2026-03-31", unit="円", basis="決算見込")
    src["tax"].update(sheet="集計表", columns=COLUMNS["tax"], fiscalYear=2026,
                      asOf="2026-06-01", unit="円", basis="市町村民税控除額（推計値含む）",
                      codeSheet="全国地方公共団体コード")
    validate(data, src)
    return data, src


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--raw", type=Path, default=HERE/"raw")
    parser.add_argument("--output", type=Path, default=HERE/"rebuilt")
    args = parser.parse_args()
    if args.download:
        fetch(args.raw)
    data, src = build(args.raw)
    args.output.mkdir(exist_ok=True, parents=True)
    save(args.output/"data.json", data, True)
    save(args.output/"sources.json", src)
    print(f"受入 {len(data)}団体、控除 {sum(x['taxRow'] is not None for x in data.values())}市区町村")


if __name__ == "__main__":
    main()
