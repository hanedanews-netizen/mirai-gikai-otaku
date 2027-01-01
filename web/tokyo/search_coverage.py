"""Write CSV to stdout from the exported index and the validated source files."""
import csv
from bs4 import BeautifulSoup
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent

def coverage(out):
    data = json.loads((ROOT/"out/titles.json").read_text())
    counts = Counter((code, year) for year, code, *_ in data["rows"])
    writer = csv.writer(out)
    writer.writerow(["自治体コード", "自治体名", "公開URL", "対象年・年度", "資料あり年数",
                     "資料未収録年", "議案名あり年数", "議案名未収録年", "サイト内検索",
                     "資料数", "議案一覧", "追加候補", "検索対象計"] +
                    [f"{i}年目の議案名・候補数（新しい順）" for i in range(1,7)])
    for c, name in sorted(data["councils"].items()):
        ward = json.loads((ROOT/c/"ward.json").read_text())
        page = (ROOT/"out"/c/"index.html").read_text()
        props = json.loads(BeautifulSoup(page,"html.parser").select_one("#__NEXT_DATA__").string)["props"]["pageProps"]
        end = props["endYear"]
        years = range(end,end-6,-1)
        docs = Counter(x["year"] for x in ward["sources"])
        missing = [str(y) for y in years if not counts[c,y]]
        absent = [str(y) for y in years if not docs[y]]
        bills = sum(b["year"] in years for b in ward["bills"])
        number = [counts[c,y] for y in years]
        total = sum(number)
        period = f"{end-5}〜{end}" + ("年度" if props["fiscal"] else "年")
        writer.writerow([c,name,f"https://hanedanews.com/gikai/{c}/",period,
                         6-len(absent),"・".join(absent),6-len(missing),"・".join(missing),
                         "あり" if total else "外部検索のみ",sum(docs[y] for y in years),
                         bills,total-bills,total,*number])

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8-sig", newline="")
    coverage(sys.stdout)
