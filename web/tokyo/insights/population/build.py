"""Rebuild the three IPSS series from pinned XLSX files without evaluating formulas."""
import argparse
import hashlib
import json
import os
import re
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path

if __package__:
    from . import check as rules
else:
    import check as rules

ROOT = Path(__file__).resolve().parent
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
EXPECTED_TYPES = {"a": 47, "0": 198, "1": 20, "2": 769, "3": 916, "9": 1}
MAX_XLSX_BYTES = 10_000_000


def save(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contents)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_files(directory, sources):
    rules.check_sources(sources)
    opener = urllib.request.build_opener(NoRedirect())
    for k, info in sources.items():
        filename = rules.TABLES[k][0]
        req = urllib.request.Request(info["url"], headers={"User-Agent": "MiraiPopulationCheck/1.0"})
        with opener.open(req, timeout=45) as response:
            data = response.read(MAX_XLSX_BYTES + 1)
        rules.need(len(data) <= MAX_XLSX_BYTES and
                   hashlib.sha256(data).hexdigest() == info["sha256"],
                   f"{filename} 配布版が異なるため更新を中止")
        save(directory / filename, data)


def texts(element):
    # Exclude pronunciation guides (rPh), which are not part of the cell value.
    return "".join(el.text or "" for part in element if part.tag != NS + "rPh"
                   for el in part.iter(NS + "t"))


def spreadsheet(path, src):
    rules.need(path.stat().st_size <= MAX_XLSX_BYTES and
               hashlib.sha256(path.read_bytes()).hexdigest() == src["sha256"], f"{src['table']} SHA-256不一致")
    with zipfile.ZipFile(path) as book:
        sheets = ET.fromstring(book.read("xl/workbook.xml")).findall(".//" + NS + "sheet")
        rules.need([s.get("name") for s in sheets] == [src["sheet"]], "シート構成の変更")
        strings = [texts(v) for v in ET.fromstring(book.read("xl/sharedStrings.xml"))]
        with book.open("xl/worksheets/sheet1.xml") as sheet:
            for _, row in ET.iterparse(sheet):
                if row.tag != NS + "row":
                    continue
                i = int(row.get("r"))
                values = {}
                for cell in row.findall(NS + "c"):
                    col = re.match("[A-Z]+", cell.get("r")).group()
                    if col not in {"A", "B", "C", "D", "E", "I", "K"}:
                        continue  # Do not read any index or percentage column.
                    rules.need(cell.find(NS + "f") is None, f"{col}{i} に数式")
                    value = cell.findtext(NS + "v")
                    if cell.get("t") == "s":
                        value = strings[int(value)]
                    values[col] = value
                row.clear()
                yield i, values


def table(path, src):
    records = {}
    counts = Counter()
    for number, r in spreadsheet(path, src):
        if number == 1:
            rules.need(r["A"].startswith(src["table"] + "　" + src["label"]), "表題不一致")
        elif number == 4:
            rules.need([r[c] for c in "ABCDE"] ==
                       ["コード", "市などの別", "都道府県", "市区町村", src["label"] + "（人）"],
                       f"{src['table']} 項目名不一致")
        elif number == 5:
            rules.need([r[c] for c in src["columns"]] ==
                       [f"{year}年" for year in src["years"]], f"{src['table']} 対象年不一致")
        elif number >= 6:
            code = str(int(r["A"])).zfill(5)
            kind = r["B"]
            counts[kind] += 1
            rules.need(code not in records, f"{src['table']} コード重複 {code}")
            rules.need((kind == "a") == (code in rules.PREFECTURES) and
                       (kind == "9") == (code == rules.REGIONAL), f"{code} 団体種別不正")
            records[code] = (number, kind, r["C"], r.get("D") or r["C"],
                             [int(r[c]) for c in src["columns"]])
    rules.need(counts == EXPECTED_TYPES, f"{src['table']} 行構成・件数不一致")
    return records


def extract(directory, sources):
    rules.check_sources(sources)
    books = {k: table(directory / spec[0], sources[k]) for k, spec in rules.TABLES.items()}
    data, names = {}, {}
    for code, (number, kind, pref, name, _) in books["total"].items():
        for key, book in books.items():
            rules.need(book[code][:4] == (number, kind, pref, name), f"{code} {key} 原表間で行が不一致")
        if kind == "0" and not 13101 <= int(code) <= 13123:
            continue  # The designated city's own council is already present.
        names[code] = (pref, name)
        data[code] = dict(row=number, **{k: book[code][4] for k, book in books.items()})
    rules.need(names.pop(rules.REGIONAL) == ("福島県", "浜通り地域"), "地域名不一致")
    ham = dict(code=rules.REGIONAL, name="福島県浜通り地域",
               members=list(rules.HAMADORI), **data.pop(rules.REGIONAL))
    for code, name in rules.HAMADORI.items():
        rules.need(code not in data, f"{code} 個別値が出現。原表の版を確認")
        data[code] = None
        names[code] = ("福島県", name)
    return data, ham, names


def handoff_data(archive):
    """Read precisely the literal JSON. Never evaluate HTML, scripts or expressions."""
    with zipfile.ZipFile(archive) as z:
        names = [i for i in z.infolist() if i.filename == "Mirai-1788.html"]
        rules.need(len(names) == 1 and names[0].file_size < 16000000, "照合用HTMLが不正")
        raw = z.read(names[0]).decode("utf-8-sig")
    start = re.search(r"<script>\s*const\s+data\s*=\s*(?=\{)", raw)
    rules.need(start is not None, "埋め込みJSONが不明")
    obj, pos = json.JSONDecoder(object_pairs_hook=rules.distinct).raw_decode(raw, start.end())
    rules.need(raw[pos:].lstrip().startswith((";", ",")), "埋め込みJSONの終端を確認できない")
    return obj


def compare_handoff(ref, data, names):
    rules.need(set(ref) == set(data), "照合用データのコードが不一致")
    checked = 0
    for code, actual in data.items():
        old = ref[code]
        rules.need(old["id"] == code and names[code] == (old["pref"], old["n"]), f"{code} 名称不一致")
        if actual is None:
            rules.need(all(old.get(k) is None for k in ("p0", "p1", "p4", "p0ref")), f"{code} 非公表の扱いが不一致")
            continue
        rules.need(actual["row"] == old["p0ref"], f"{code} 原表行不一致")
        for k, field in (("total", "p0"), ("young", "p1"), ("older", "p4")):
            rules.need(actual[k] == old[field], f"{code} {k} 値不一致")
            checked += len(actual[k])
    return checked


def main():
    parser = argparse.ArgumentParser(description="社人研の原表から個別推計と地域一括推計を照合・再生成")
    parser.add_argument("--raw", type=Path, required=True, help="原表専用ディレクトリ")
    parser.add_argument("--download", action="store_true", help="指定版を公式サイトから取得")
    parser.add_argument("--write", action="store_true", help="全検証に成功した場合のみ公開用JSONを再生成")
    parser.add_argument("--handoff", type=Path, help="照合したい引き継ぎZIPを任意指定")
    parser.add_argument("--roster", type=Path)
    args = parser.parse_args()
    sources = rules.read(ROOT / "sources.json")
    if args.download:
        fetch_files(args.raw, sources)
    data, ham, names = extract(args.raw, sources)
    roster = rules.roster_path(args.roster)
    result = rules.verify(data, ham, rules.read(roster) if roster is not None else None)
    result["rosterChecked"] = roster is not None
    if args.handoff:
        result["handoffCells"] = compare_handoff(handoff_data(args.handoff), data, names)
    if args.write:
        save(ROOT / "data.json", rules.encode(data))
        save(ROOT / "hamadori.json", (json.dumps(ham, ensure_ascii=False, indent=2, sort_keys=True)+"\n").encode())
    rules.need(data == rules.read(ROOT / "data.json") and ham == rules.read(ROOT / "hamadori.json"),
               "公開用JSONと原表が不一致")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, OSError, ValueError, ET.ParseError, zipfile.BadZipFile) as e:
        raise SystemExit(f"照合失敗　{e}") from None
