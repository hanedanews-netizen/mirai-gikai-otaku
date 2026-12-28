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
NUMBER = r"(?:(?:議案|議)[0-9]{1,4}|第[0-9]{1,4}号議案|(?:発議|承認|会|報告議案)第[0-9]{1,4}号|発委第[0-9]{1,4}号|(?:(?:市長|町長|村長|区長|知事|議員|委員会)?(?:提出)?議案|議)?第[0-9]{1,4}号)"
SESSION = r"(?:令和[0-9]{1,2}|20[0-9]{2})年(?:第[0-9]{1,2}回(?:\([0-9]{1,2}月\))?[^第年月]{0,18}?|(?:[1-9]|1[012])月)(?:定例会|臨時会|定例議会|臨時議会)"
HEAD = {"議案番号","番号","議案第","議案の番号","議案番号等","議案等番号","議案等の番号","議案No.","議案番号・種別"}
NAME = {"議案名","件名","議案件名","議案の名称","議題","案名","議事事件","議案件名等","議案等の件名","議案等の名称","議案等名","議案等","議案の件名","議案の題名","議案名称","議件名","題名","事件名","付議事件名","議案等件名","案件名","議件","件名・題名"}
STATE = {"議決結果","採決結果","審議結果","結果","審議状況","議決の結果","本会議議決結果","本会議の結果","本会議採決結果","議決等の結果","採決の結果","議決・採決結果","議決状況","議決区分","議決内容","審議の結果","議決結果等"}

def norm(s):
    return re.sub(r"\s", "", unicodedata.normalize("NFKC",s))

def headers(table):
    """Collapse up to three header tiers. Reject ambiguous or truncated data."""
    for i,row in enumerate(table[:5]):
        if any(re.fullmatch(NUMBER,c) for c in row):break
        if not HEAD.intersection(row):continue
        head=list(row)
        j=i+1
        while j<len(table) and j<=i+2:
            lower=table[j]
            if len(lower)!=len(head) or not (HEAD|NAME|STATE).intersection(lower):break
            if any(re.fullmatch(NUMBER,c) for c in lower):break
            head=[b if b in HEAD|NAME|STATE or a not in HEAD|NAME|STATE else a
                  for a,b in zip(head,lower)]
            j+=1
        return head,table[j:]
    if any(re.fullmatch(NUMBER,c) for row in table for c in row):
        raise ValueError("unknown table")
    return [],[]


def decision(text):
    text=re.sub(r"^(?:(?:令和[0-9]{1,2}|20[0-9]{2})年)?[0-9]{1,2}月[0-9]{1,2}日","",text)
    text=re.sub(r"^(?:全会一致|全員賛成|賛成多数)で?(?=(?:原案)?可決$)","",text)
    text=re.sub(r"(?<=可決)(?:確定|全会一致|賛成多数)$","",text)
    if text in RESULTS:return text
    match=re.fullmatch(r"((?:原案)?(?:可決|否決))[(](?:全員賛成|賛成全員|賛成多数|賛成少数|全会一致|全員一致|全員異議なし|多数|全員)[)]",text)
    if match:
        if "可決" in match[1] and "少数" in text:raise ValueError("inconsistent result")
        if "否決" in match[1] and "賛成少数" not in text:raise ValueError("inconsistent result")
        return match[1]
    raise ValueError("unknown decision")


def strip_attachment(value):
    return re.sub(r"[（(【\[]PDF(?:形式|ファイル)?[:・/]?[0-9.,]+(?:キロバイト|メガバイト|KB|MB)[）)】\]]$","",value,flags=re.I)


def parse_tables(tables):
    rows=[]
    for table in tables:
        if not table:continue
        head,body=headers(table)
        if any(re.search("委員会|委員長|審査結果",cell) for row in table[:len(table)-len(body)] for cell in row):
            raise ValueError("committee vote")
        if not head:continue
        def col(options):
            matches=[i for i,x in enumerate(head) if x in options]
            if len(matches)!=1:raise ValueError("ambiguous header")
            return matches[0]
        no,name=col({"議案番号"} if "議案番号" in head else HEAD),col(NAME)
        state=col(STATE) if STATE.intersection(head) else None
        if state is None and any(re.search("結果|議決内容|議決状況",h) for h in head):
            raise ValueError("unclear decision header")
        if not body:raise ValueError("empty table")
        last=""
        for row in body:
            if row==head:continue
            if len(row)!=len(head):raise ValueError("ragged table")
            number=strip_attachment(row[no])
            if re.fullmatch(r"\d{1,4}",number) and head[no]=="議案番号":number="議案"+number
            if not row[no] and row[name] in ("議員派遣の件","議員派遣の件について"):
                last=""
                continue
            if re.fullmatch(r"(?:報告[0-9]+|報第[0-9]+号)",row[no]):
                last=""
                continue
            if re.fullmatch(r"(?:報告|陳情|請願|諮問|認定|同意|選挙|決議案|意見書案)第[0-9]+号",row[no]):
                last=""
                continue
            result=""
            if state is not None:
                if row[state] in ("〃","同上") and last:
                    result=last
                else:
                    result=decision(row[state])
                last=result
            rows.append([number,strip_attachment(row[name]),result])
    return rows


def counted_rows(text,ocr=False):
    # Counted lists without grid lines. Never infer the end of a wrapped title.
    total=re.findall(r"(?:合計|全)\s*(\d+)\s*件",text)
    if len(total)!=1:return []
    heading=re.search(r"議案番号(?:件名|議案名)(議決結果|採決結果|審議結果)?",norm(text))
    if not heading:return []
    if ocr and not any(re.fullmatch(r"議案番号(?:件名|議案名)(?:議決結果|採決結果|審議結果)?",norm(line)) for line in text.splitlines()):
        raise ValueError("unclear OCR columns")
    rows=[]
    for line in text.splitlines():
        value=norm(line)
        match=re.fullmatch(r"((?:議案|議員提出議案|議)?第[0-9]{1,4}号)(.+?)"+
                           (r"(原案可決|原案否決|可決|否決)" if heading[1] else r"()"),value)
        if match:
            if heading[1] and (match[2].endswith(("修正","原案","可決","否決","一部","撤回"))
                or (not ocr and not re.search(r"\s"+re.escape(match[3])+r"\s*$",line))):
                raise ValueError("ambiguous vote boundary")
            if not heading[1] and re.search("可決|否決|承認$|同意$",match[2]):raise ValueError("unexpected result")
            rows.append([match[1],match[2],"" if ocr else match[3]])
        elif rows and value and not re.fullmatch(r"(?:全|合計)\d+件|\d+|-\d+-|\d+ページ|\d+\/\d+|議案番号(?:議案名|件名)(?:議決結果)?",value):
            raise ValueError("possible wrapped title")
    if not rows or len(rows)!=int(total[0]) or len(re.findall(r"第\s*\d+\s*号",text))!=len(rows):
        raise ValueError("partial PDF")
    return rows


def pdf_rows(page):
    if page.get("method") not in ("text","ocr-consensus"):return []
    text=unicodedata.normalize("NFKC",page["text"])
    if not text.rstrip("\n\r ").endswith("\f") or "�" in text or text.count("\f")!=page.get("pageCount",text.count("\f")):
        raise ValueError("incomplete PDF")
    if page["method"]=="ocr-consensus":return counted_rows(text,True)
    if page.get("grids"):
        rows=parse_tables(page["grids"])
        if rows:
            # Require evidence from both independent text and grid extraction.
            flat=norm(text)
            numbers=re.findall(r"(?:議案|議員提出議案|議)?第[0-9]{1,4}号",flat)
            if len(numbers)!=len(rows):raise ValueError("PDF grid count")
            for i,(number,title,result) in enumerate(rows):
                if numbers[i]!=number or flat.count(number+title)!=1:raise ValueError("PDF grid conflict")
                tail=flat.split(number+title,1)[1]
                if i+1<len(rows):tail=tail.split(rows[i+1][0],1)[0]
                if result and (result not in tail or (result in ("可決","否決") and "原案"+result in tail)):
                    raise ValueError("PDF result conflict")
            totals=re.findall(r"(?:合計|全)(\d+)件",flat)
            if totals and totals!=[str(len(rows))]:raise ValueError("PDF total")
            return rows
    return counted_rows(text)


def scan_evidence(page,raw):
    """An official listing and *both* readings must identify the same meeting."""
    if page.get("method") not in ("ocr-consensus","ocr-review","ocr-reference"):return None
    if page.get("confidence",100)<60:return None
    if page["method"]!="ocr-consensus" and not page.get("alternate"):return None
    readings=[page["text"],page.get("alternate",page["text"])]
    if any(t.count("\f")!=page["pageCount"] or not t.endswith("\f") for t in readings):return None
    parents=[p for p in raw["pages"] if page["url"] in p.get("links",{})]
    for parent in parents:
        label=norm(parent["links"][page["url"]])
        kind=re.search(r"議決結果|採決結果|議案一覧|議案目録|議案件名|提出議案|審議結果|議案等一覧",label)
        if not kind or re.search(r"予定|速報|\(案\)|議会だより",label):continue
        meetings=set(re.findall(SESSION,label)) or set(re.findall(SESSION,parent.get("title","")))
        if len(meetings)!=1:continue
        session=next(iter(meetings))
        if not all(session in norm(t[:180]) for t in readings):continue
        if any(re.search(r"速報|予定|\(案\)|委員会報告",norm(t[:100])) for t in readings):continue
        if not all(re.search("議案|議決|採決",norm(t[:200])) for t in readings):continue
        return session,kind[0]
    return None


def verified_scan(page):
    if page.get("method")=="ocr-reference":raise ValueError("OCR reference only")
    if page.get("method")!="ocr-review":return page
    if page["confidence"]<80:raise ValueError("low OCR confidence")
    left,right=page["text"],page["alternate"]
    a,b=(set(re.findall(SESSION,norm(t[:150]))) for t in (left,right))
    if len(a)!=1 or a!=b:raise ValueError("OCR meeting mismatch")
    normalized=[]
    for text in (left,right):
        # Drop only explicit page counters; compare all remaining rows and their order.
        lines=[norm(line) for line in text.splitlines() if norm(line) and
               not re.fullmatch(r"(?:-\d+-|\d+/\d+|\d+ページ)",norm(line))]
        normalized.append(lines)
    if normalized[0]!=normalized[1]:raise ValueError("OCR disagreement")
    rows=counted_rows(left,True)
    if not rows or rows!=counted_rows(right,True):
        raise ValueError("OCR count")
    return {**page,"method":"ocr-consensus"}


def document(page,code):
    page=verified_scan(page)

    title=page.get("title","") if not page.get("pdf") else norm(page.get("text","")[:150])
    meetings=list(dict.fromkeys(re.findall(SESSION,title)))
    if not meetings and page.get("tables"):
        headings=page.get("heading",[])
        meetings=list(dict.fromkeys(re.findall(SESSION," ".join(headings))))
        if len(meetings)==1:title+=" "+meetings[0]
    labelled=any(t and any(c in HEAD for c in t[0]) and any(c in NAME for c in t[0])
                 for t in page.get("tables",[]))
    if len(meetings)!=1 and labelled:raise ValueError("missing or ambiguous session")
    if len(meetings)!=1 or not (labelled or re.search("議案|議決|採決|審議結果",title)):return
    if re.search(r"速報|結果(?:表)?(?:予[定想]|\(案\))",title):raise ValueError("provisional")
    if re.search("委員会|委員長|審査報告",title+" ".join(page.get("heading",[]))):
        raise ValueError("committee document")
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
    if not page.get("pdf"):
        totals=[int(x) for h in page.get("heading",[]) for x in re.findall(r"(?:全|合計)([0-9]+)件",h)]
        if totals and set(totals)!={len(rows)}:raise ValueError("HTML count")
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
        if d and p.get("method","").startswith("ocr-"):
            evidence=scan_evidence(p,raw)
            if not evidence or evidence[0]!=d["session"]:raise ValueError("OCR metadata conflict")
        if d:result.append(d)
    return result

def official_records(raw,code):
    # The publication unit here is the official file, independent of extracted rows.
    records=[]
    if code in ("13107","13118"):return records
    for page in complete_pages(raw,code):
        if not page.get("pdf"):continue
        if page.get("method") in ("ocr-consensus","ocr-review","ocr-reference"):
            identity=scan_evidence(page,raw)
            if identity:
                meeting,kind=identity
                year=int(re.search(r"\d+",meeting)[0])+(2018 if meeting.startswith("令和") else 0)
                if 2022<=year<=NOW.year:
                    records.append(dict(year=year,url=page["url"],title=meeting+"・"+kind,
                                        topics="",checked=raw["checked"][:10]))
            continue
        if page.get("method")!="text":continue
        text=page["text"]
        if not text.rstrip("\n\r ").endswith("\f") or "�" in text:continue
        header=norm(text[:180])
        match=re.match(r"("+SESSION+r")(?:\(\d{1,2}月\))?(議決結果表?|採決結果表?|提出議案一覧|議案一覧|審議結果|議案目録|議案件名表|付議事件表|議案等一覧)",header)
        if not match or len(re.findall(SESSION,norm(text)))!=1:continue
        if re.search(r"速報|予定|\(案\)|委員会報告",header[:match.end()+6]):continue
        body=norm(text)[match.end():]
        if re.search(r"議案第[0-9]{1,4}号[一-龠ぁ-んァ-ン]",body):
            pass
        elif (not re.search(r"(?:議案番号|番号.{0,8}議案|議案件名|番号件名)",header)
              or not re.search(r"(?:議案|議決|採決|可決|否決|第[0-9]+号)",body[8:])):
            continue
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
            if any(b["source"]==url and b["number"] and not same(b) and
                   re.findall(r"[0-9]+",norm(b["number"]))==re.findall(r"[0-9]+",number) for b in related):
                raise ValueError("number notation conflict")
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
    stats=Counter()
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
        raw={}
        before=copy.copy(counts)
        document_hold=False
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
                document_hold=True
                print(code,"bill extraction held")
            if new!=w:
                saved[code]=w=new
                counts["updated"]+=1
            elif docs or records:counts["unchanged"]+=1
            else:counts["no_supported_source"]+=1
        except (ValueError,KeyError,TypeError,FileNotFoundError) as e:
            counts["held"]+=1
            print(code,"held",str(e)[:50] if isinstance(e,ValueError) and str(e).isascii() and str(e).replace(" ","").isalpha() else type(e).__name__)
        pages=raw.get("pages",[])
        errors=raw.get("errors",[])
        metrics=dict(pages=len(pages),errors=len(errors),remaining=int(raw.get("remaining",False)),
                     merged=sum(bool(p.get("merged")) for p in pages),
                     grid=sum(bool(p.get("grids")) for p in pages),
                     ocr=sum(p.get("method")=="ocr-consensus" for p in pages),
                     ocr_source=sum(bool(scan_evidence(p,raw)) for p in pages),
                     ocr_review=sum(p.get("method") in ("ocr-review","ocr-reference") for p in pages),
                     ocr_hold=sum("OCR" in err or "scan over" in err for _,err in errors),
                     restricted=sum("robots" in err or "deferred" in err for _,err in errors),
                     bill_hold=int(document_hold))
        stats.update(metrics)
        outcome=next(iter(counts-before))
        print("COUNCIL",code,outcome,json.dumps(metrics,separators=(",",":")))
        if code in saved:
            path.write_text(json.dumps(w,ensure_ascii=False,indent=2)+"\n")
        if w.get("changes"):feed(w)
    snapshot=dict(version=version,period=[NOW.year,NOW.month>=4],wards=saved)
    print("Scan totals",dict(stats))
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
