"""Index only self-contained numbered rows in explicitly dated plenary vote grids."""
import re
from datetime import date
from urllib.parse import urlsplit

from archive_titles import END, valid_name
from integrity import normalize


PAPER = re.compile("議会だより|議会たより|議会報|ぎかいだより|広報議会|議会広報|市会だより|議会通信")
# Never cross a line break from a publication date to a meeting name.
SESSION = re.compile(r"(?:令和(\d{1,2})|(20\d\d))年(?:第\d+回(?:\(\d+月\))?|\d+月|\(第\d+回\)\d+月)?"
                     r"(?:[ぁ-んァ-ン一-龥々]{1,9}議会)?(?:臨時|定例)(?:会|議会)")
OPENING = re.compile(r"(?:令和(\d{1,2})|(20\d\d))年(\d+)月(\d+)日\(\d+時(?:\d+分)?開会\)")
HEADER = re.compile(r"(?:議案等?)?番号(?:議案等?件名|議案等?名|件名)(?:議決|審議|採決)?(?:の)?結果(?:賛否の多少付託委員会)?")
BLOCK = re.compile("委員会の?審査|委員会報告|委員長報告|概要|要旨|一般質問|予定|抜粋|一部掲載|賛否の分かれ|訂正|速報|模擬")
VOTE = r"(?:(?:賛成多数|全会一致)、?)?(?:原案)?(?:可決|否決|認定|同意|承認|撤回|継続審査)"
OTHER = re.compile(r"(?:報告|報|認定|承認|同意|諮問)第\d{1,4}号.{5,160}(?:"+VOTE+r"|報告済み)(?:全員|多数)?")
ROW = re.compile(r"(議(?:案)?第\d{1,4}号)(.{5,160}?)"+VOTE+r"(?:全員|多数|全会一致|賛成多数)?")
BAD = re.compile(r"^[の、。・にをがー:(]|議案第|日程第|可決|認定済|提出者|議決結果|議案番号|○|×|賛成|反対|"
                 r"―|※|[。�\x00-\x1f]|第\d+号(?!\))|\.\.|事業概要|予算額|発行|質疑")


def _year(prefix):
    # Require the actual meeting year alongside the table. Neither a cover
    # date, a PDF label nor a fiscal year inside a title qualifies.
    years=set()
    for line in prefix:
        if re.search("発行|発刊|発行日|編集|発行所|号発行", line):
            continue
        for m in SESSION.finditer(line):
            years.add(2018+int(m[1]) if m[1] else int(m[2]))
        m=OPENING.fullmatch(line)
        if m and any(re.fullmatch(r"第\d+回(?:定例|臨時)(?:会|議会)",s) for s in prefix):
            y=2018+int(m[1]) if m[1] else int(m[2])
            years.add(date(y,int(m[3]),int(m[4])).year)
    if len(years)==1:
        return years.pop()


def extract(page, ward):
    from daily import CODES
    text=page.get("text","")
    if (not page.get("pdf") or page.get("more") or page.get("method")!="text"
        or text.count("\f")!=page.get("pageCount") or not text.rstrip(" \r\n").endswith("\f")):
        return
    url=urlsplit(page["url"])
    if url.scheme!="https" or not url.netloc or url.username is not None:
        return
    if url.netloc not in {urlsplit(v).netloc for v in CODES.get(ward["code"],[ward.get("url","")])}:
        return
    if not PAPER.search(normalize(page.get("label","")+page.get("context","")+text[:600])):
        return
    council=normalize(ward["name"])
    rows={}
    years=set()
    for sheet in text.split("\f"):
        if "号" not in sheet or "名" not in sheet:
            continue
        lines=[normalize(x) for x in sheet.splitlines() if x.strip()]
        for i,line in enumerate(lines):
            if not HEADER.fullmatch(line):
                continue
            prefix=lines[max(0,i-6):i]
            if BLOCK.search("".join(prefix)):
                continue
            try:
                year=_year(prefix)
            except ValueError:
                return
            if not year:
                continue
            # A wrapped row can mix a neighbour's title and a result. Keep
            # only consecutive complete, single-line, unambiguous records.
            run=[]
            for row in lines[i+1:]:
                if not run and OTHER.fullmatch(row):
                    continue
                if line.endswith("付託委員会"):
                    row=re.sub(r"(?<=全会一致)[一-龥]{2,8}$","",row)
                match=ROW.fullmatch(row)
                if not match:
                    break
                n,name=match.groups()
                if not valid_name(name) or not END.search(name) or BAD.search(name):
                    break
                if any(abs(2018+int(y)-year)>1 for y in re.findall(r"令和(\d+)年度",name)):
                    return
                run.append((n,name))
            if len(run)<2 or council not in "".join(name for _,name in run):
                continue
            for n,name in run:
                if n in rows:
                    return
                rows[n]=name
            years.add(year)
    if not rows or len(years)!=1 or len(rows)>600:
        return
    year=years.pop()
    return dict(url=page["url"],year=year,session=str(year)+"年議会だより・議決結果表",
                rows=[[n,t,""] for n,t in rows.items()])
