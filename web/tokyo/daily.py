"""Replay the last accepted changes on the source snapshot, then validate new ones."""
import copy
import hashlib
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from order import ROOT, sort_ward, EXPLICIT

NOW = datetime.now(ZoneInfo("Asia/Tokyo"))
DATE = NOW.date().isoformat()
CODES = json.loads((ROOT/"councils.json").read_text())
RESULTS = {"原案可決":"enacted","可決":"enacted","否決":"rejected","原案否決":"rejected",
           "審議中":"introduced","継続審査":"introduced","提出予定":"preparing"}
RESULTS.update({label:label for label in EXPLICIT})
NUMBER = r"(?:議案[0-9]{1,4}|発委第[0-9]{1,4}号|(?:(?:市長|町長|村長|区長|知事|議員|委員会)?(?:提出)?議案|議)?第[0-9]{1,4}号)"
SESSION = r"(?:令和[0-9]{1,2}|20[0-9]{2})年第[0-9]{1,2}回[^第年月]{0,18}?(?:定例会|臨時会)"
HEAD = {"議案番号","番号","議案第","議案の番号"}
NAME = {"議案名","件名","議案件名","議案の名称","議題","案名","議事事件"}
STATE = {"議決結果","採決結果","審議結果","結果","審議状況","議決の結果"}

def norm(s):
    return re.sub(r"\s", "", unicodedata.normalize("NFKC",s))

def parse_tables(tables):
    rows=[]
    for table in tables:
        if not table: continue
        head=table[0]
        if not any(c in HEAD for c in head):
            if any(re.fullmatch(NUMBER,c) for row in table for c in row):
                raise ValueError("unknown table")
            continue
        def col(options):
            matches=[i for i,x in enumerate(head) if x in options]
            if len(matches)!=1: raise ValueError("ambiguous header")
            return matches[0]
        no,name=col(HEAD),col(NAME)
        state=col(STATE) if any(x in STATE for x in head) else None
        if len(table)<2: raise ValueError("empty table")
        for row in table[1:]:
            if len(row)!=len(head):raise ValueError("ragged table")
            if not row[no] and row[name] in ("議員派遣の件","議員派遣の件について"):continue
            if re.fullmatch(r"報告[0-9]+",row[no]):continue
            if re.fullmatch(r"(?:報告|陳情|請願|諮問|認定|同意|選挙|決議案|意見書案)第[0-9]+号",row[no]):continue
            result=row[state] if state is not None else ""
            if state is not None and result not in RESULTS:raise ValueError("unknown decision")
            title=re.sub(r"\(PDF形式[0-9.,]+(?:キロバイト|メガバイト|KB|MB)\)$","",row[name])
            rows.append([row[no],title,result])
    return rows

def pdf_rows(page):
    # Only text PDFs with a declared total and complete single-line records.
    if page.get("method")!="text":return []
    if not page["text"].rstrip("\n\r ").endswith("\f") or "�" in page["text"]:
        raise ValueError("incomplete PDF")
    text=unicodedata.normalize("NFKC",page["text"])
    total=re.findall(r"(?:合計|全)\s*(\d+)\s*件",text)
    if len(total)!=1 or not re.search(r"議案番号\s+件名\s+議決結果",text):return []
    rows=[]
    for line in text.splitlines():
        match=re.fullmatch(r"\s*("+NUMBER+r")\s+(.+?)\s+(原案可決|可決|否決|原案否決)\s*",line)
        if match:rows.append([match[1],norm(match[2]),match[3]])
    if len(rows)!=int(total[0]) or len(re.findall(r"第\s*\d+\s*号",text))!=len(rows):
        raise ValueError("partial PDF")
    return rows

def document(page,code):

    title=page.get("title","") if not page.get("pdf") else norm(page.get("text","")[:150])
    meetings=re.findall(SESSION,title)
    labelled=any(t and any(c in HEAD for c in t[0]) and any(c in NAME for c in t[0])
                 for t in page.get("tables",[]))
    if len(meetings)!=1 or not (labelled or re.search("議案|議決|採決|審議結果",title)):return
    if re.search(r"速報|結果(?:表)?(?:予[定想]|\(案\))",title):raise ValueError("provisional")
    if page.get("more"):raise ValueError("pagination")
    session=meetings[0]
    year=int(re.search(r"\d+",session)[0])+(2018 if session.startswith("令和") else 0)
    if code in ("13107","13118"):
        months=set(re.findall(r"(?:令和\d+|20\d\d)年(\d{1,2})月",title))
        if len(months)!=1:return
        year-=int(next(iter(months)))<4
    if not 2022<=year<=NOW.year:return
    rows=pdf_rows(page) if page.get("pdf") else parse_tables(page.get("tables",[]))
    if not rows:
        if page.get("pdf") or re.search("一覧|議決結果|審議結果|採決結果",title):
            raise ValueError("unreadable agenda")
        return
    if len(rows)>600 or len(set(r[0] for r in rows))!=len(rows):raise ValueError("numbers")
    for number,name,result in rows:
        if not re.fullmatch(NUMBER,number) or not 5<=len(name)<=240 or not re.search("[一-龠]",name):
            raise ValueError("bad bill")
        if re.search(r"[<>\x00-\x1f�…]|\.\.\.|(?:PDF|ダウンロード|ファイルサイズ)",name,re.I):
            raise ValueError("truncated or link")
    return dict(url=page["url"],year=year,session=session,rows=rows)

def complete_pages(raw,code):
    pages=raw["pages"]
    urls={p["url"] for p in pages}
    if (raw["code"]!=code or raw["errors"] or raw["remaining"] or len(urls)!=len(pages)
        or not set(CODES[code])<=urls or any(set(p.get("links",{}))-urls for p in pages)):
        raise ValueError("incomplete")
    hosts={urlsplit(u).netloc for u in CODES[code]}
    for p in pages:
        u=urlsplit(p["url"])
        if u.scheme!="https" or u.netloc not in hosts or u.username:raise ValueError("untrusted")
    return pages

def batch(raw,code):
    result=[]
    for p in complete_pages(raw,code):
        d=document(p,code)
        if d:result.append(d)
    return result

def official_records(raw,code):
    # The publication unit here is the official file, independent of extracted rows.
    records=[]
    if code in ("13107","13118"):return records
    for page in complete_pages(raw,code):
        if not page.get("pdf") or page.get("method")!="text":continue
        text=page["text"]
        if not text.rstrip("\n\r ").endswith("\f") or "�" in text:continue
        header=norm(text[:180])
        match=re.match("("+SESSION+")(議決結果表?|採決結果表?|提出議案一覧|議案一覧|審議結果)",header)
        if not match or len(re.findall(SESSION,norm(text)))!=1:continue
        if re.search(r"速報|予定|\(案\)",header[:match.end()+6]):continue
        if not re.search(r"(?:議案番号|番号.{0,8}議案|議案件名)",header):continue
        if not re.search(r"(?:議案|議決|採決|可決|否決)",norm(text[180:])):continue
        meeting,kind=match.groups()
        year=int(re.search(r"\d+",meeting)[0])+(2018 if meeting.startswith("令和") else 0)
        if 2022<=year<=NOW.year:
            records.append(dict(year=year,url=page["url"],title=meeting+"・"+kind,
                                topics="",checked=raw["checked"][:10]))
    return records

def add_records(ward,records):
    known={s["url"] for s in ward["sources"]}
    changes=[]
    for source in records:
        if source["url"] in known:continue
        known.add(source["url"])
        ward["sources"].append(source)
        changes.append(dict(date=source["checked"],type="公式資料追加",title=source["title"],url=source["url"]))
    if changes:ward["changes"]=(changes+ward.get("changes",[]))[:30]
    return sort_ward(ward)

def merge(ward,docs,date):
    sources={s["url"]:s for s in ward["sources"]}
    changes=[]
    for d in sorted(docs,key=lambda x: not any(row[2] for row in x["rows"])):
        url,year,session=d["url"],d["year"],d["session"]
        src=sources.get(url)
        if src and src["year"]!=year:raise ValueError("year mismatch")
        kinds=set()
        for number,name,result in d["rows"]:
            def same(b):
                return (sources[b["source"]]["year"]==year and norm(b["name"])==name
                        and (norm(b["number"])==number))
            related=[b for b in ward["bills"]+ward.get("titleIndex",[]) if sources[b["source"]]["year"]==year and norm(b["name"])==name]
            unnumbered=[b for b in related if b["source"]==url and not b["number"] and b in ward.get("titleIndex",[])]
            if len(unnumbered)==1 and sum(row[1]==name for row in d["rows"])==1:
                unnumbered[0]["number"]=number
                kinds.add("議案番号補完")
            if any(not same(b) and (not b["number"] or norm(b["number"]).split("第")[-1]==number.split("第")[-1]) for b in related):
                raise ValueError("ambiguous proposer or number")
            if any(b["source"]!=url and same(b) and session not in norm(sources[b["source"]]["title"]) for b in related):
                raise ValueError("ambiguous session")
            bills=[b for b in ward["bills"] if same(b)]
            candidates=[b for b in ward.get("titleIndex",[]) if same(b)]
            if any(b["source"]!=url for b in bills):
                if result and any(b["status"]!=RESULTS[result] for b in bills):raise ValueError("cross-source conflict")
                continue
            if any(b["source"]==url and norm(b["number"])==number and norm(b["name"])!=name
                   for b in ward["bills"]+ward.get("titleIndex",[])):raise ValueError("conflicting identity")
            if not result and (bills or candidates):continue
            if result and bills and bills[0]["status"]==RESULTS[result]:continue
            if not src:
                src=dict(url=url,year=year,title=session+"・議案",checked=date,topics="")
                sources[url]=src
                ward["sources"].append(src)
            if not result:
                ward.setdefault("titleIndex",[]).append(dict(source=url,name=name,number=number))
            else:
                if len(bills)>1:raise ValueError("ambiguous result")
                if bills and bills[0]["status"] not in ("introduced","preparing") and RESULTS[result] in ("introduced","preparing"):
                    raise ValueError("status regression")
                bill=bills[0] if bills else dict(name=name,number=number,source=url,year=year,session=src["title"],tags=[])
                bill.update(status=RESULTS[result],result=result,evidence=url,verified=date)
                if not bills:ward["bills"].append(bill)
                for candidate in candidates:ward["titleIndex"].remove(candidate)
            kinds.add("結果変更・訂正" if bills else "過去年の補完" if year<int(date[:4]) else "議案・結果追加")
        if kinds:
            changes.append(dict(date=date,type="、".join(sorted(kinds)),title=src["title"],url=url))
    if changes:
        ward["changes"]=(changes+ward.get("changes",[]))[:30]
    return sort_ward(ward)

def feed(ward):
    code=ward["code"]
    dest=ROOT/"public"/code/"feed.xml"
    dest.parent.mkdir(exist_ok=True,parents=True)
    url="https://hanedanews.com/gikai/"+code+"/"
    root=ET.Element("feed",xmlns="http://www.w3.org/2005/Atom")
    def tag(node,name,text):
        ET.SubElement(node,name).text=text
    tag(root,"id",url)
    tag(root,"title",ward["name"]+" 議案更新")
    tag(ET.SubElement(root,"author"),"name","羽田ゆきまさ")
    ET.SubElement(root,"link",href=url+"feed.xml",rel="self")
    tag(root,"updated",ward["changes"][0]["date"]+"T00:00:00+09:00")
    for change in ward["changes"]:
        item=ET.SubElement(root,"entry")
        tag(item,"id","urn:sha256:"+hashlib.sha256(json.dumps(change,sort_keys=True).encode()).hexdigest())
        tag(item,"title",change["type"]+" "+change["title"])
        tag(item,"updated",change["date"]+"T00:00:00+09:00")
        ET.SubElement(item,"link",href=change["url"])
    ET.ElementTree(root).write(dest,encoding="utf-8",xml_declaration=True)

def main(folder,portal,version):
    state=portal/"updates.json"
    old=json.loads(state.read_text()) if state.exists() else {}
    if not state.exists() and (portal/"regions").exists():raise ValueError("missing previous snapshot")
    saved=copy.deepcopy(old.get("wards",{}))
    counts=Counter()
    if len(CODES)!=1788:raise ValueError("incomplete registry")
    for code in CODES:
        path=ROOT/code/"ward.json"
        base=json.loads(path.read_text())
        w=sort_ward(saved.get(code,base))
        if w["code"]!=code:raise ValueError(code)
        if folder is None:
            if w.get("changes"):feed(w)
            counts["restored"]+=1
            continue
        try:
            raw=json.loads((folder/(code+".json")).read_text())
            records=official_records(raw,code)
            new=add_records(copy.deepcopy(w),records)
            try:
                docs=batch(raw,code)
                new=merge(copy.deepcopy(new),docs,raw["checked"][:10])
            except ValueError:
                if not records:raise
                docs=[]
                print(code,"bill extraction held")
            if new!=w:
                saved[code]=w=new
                counts["updated"]+=1
            elif docs or records:counts["unchanged"]+=1
            else:counts["no_supported_source"]+=1
        except (ValueError,KeyError,TypeError,FileNotFoundError) as e:
            counts["held"]+=1
            print(code,"held",type(e).__name__)
        if code in saved:
            path.write_text(json.dumps(w,ensure_ascii=False,indent=2)+"\n")
        if w.get("changes"):feed(w)
    snapshot=dict(version=version,period=[NOW.year,NOW.month>=4],wards=saved)
    print("Summary",dict(counts))
    (ROOT/"public").mkdir(exist_ok=True)
    (ROOT/"public/updates.json").write_text(json.dumps(snapshot,ensure_ascii=False,separators=(",",":")))
    if old==snapshot:print("No publication needed")

def restore(portal):
    state=portal/"updates.json"
    if not state.exists():
        if (portal/"regions").exists():raise ValueError("missing previous snapshot")
        return
    saved=json.loads(state.read_text())["wards"]
    for code,w in saved.items():
        if code not in CODES or w["code"]!=code:raise ValueError("invalid previous snapshot")
        (ROOT/code/"ward.json").write_text(json.dumps(sort_ward(w),ensure_ascii=False,indent=2)+"\n")

if __name__=="__main__":
    if sys.argv[1]=="restore":restore(Path(sys.argv[2]))
    else:main(None if sys.argv[1]=="rebuild" else Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
