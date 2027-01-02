"""Replay the last accepted changes on the source snapshot, then validate new ones."""
import copy
from integrity import DATE as DECISION_DATE, year_of, split_sessions, validate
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
NUMBER = r"(?:[定臨]第[0-9]{1,4}号議案|議案議第[0-9]{1,4}号|(?:議案|議)[0-9]{1,4}|第[0-9]{1,4}号議案|(?:発議|承認|会|報告議案|専決|委員会|議員)第[0-9]{1,4}号|発委第[0-9]{1,4}号|(?:(?:市長|町長|村長|区長|知事|議員|委員会)?(?:提出)?議案|議)?第[0-9]{1,4}号)"
SESSION = r"(?:令和[0-9]{1,2}|20[0-9]{2})年(?:第[0-9]{1,2}回(?:\([0-9]{1,2}月\)|[0-9]{1,2}月)?[^第年月]{0,18}?|(?:[1-9]|1[012])月)(?:定例会|臨時会|定例議会|臨時議会|通常会議|定例月会議|(?<=月)会議)"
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


def parse_tables(tables,*,titles_only=False):
    rows=[]
    for table in tables:
        if not table:continue
        head,body=headers(table)
        if not titles_only and any(re.search("委員会|委員長|審査結果",cell) for row in table[:len(table)-len(body)] for cell in row):
            raise ValueError("committee vote")
        if not head:continue
        def col(options):
            matches=[i for i,x in enumerate(head) if x in options]
            if len(matches)!=1:raise ValueError("ambiguous header")
            return matches[0]
        no,name=col({"議案番号"} if "議案番号" in head else HEAD),col(NAME)
        state=col(STATE) if not titles_only and STATE.intersection(head) else None
        if not titles_only and state is None and any(re.search("結果|議決内容|議決状況",h) for h in head):
            raise ValueError("unclear decision header")
        if not body:raise ValueError("empty table")
        last=""
        for row in body:
            if row==head:continue
            if len(row)!=len(head):raise ValueError("ragged table")
            number=re.sub(r"(?<=号)議会資料$", "", strip_attachment(row[no]))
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


def short_list(page,text):
    """One-page, titles-only catalogs with explicit sequential row numbers."""
    if page.get("pageCount")!=1 or not page.get("rawOrder"):return []
    if norm(text)!=norm(page["rawOrder"]):return []
    lines=[norm(line) for line in text.splitlines() if norm(line)]
    if not lines or not re.fullmatch(SESSION+r"(?:議案目録|提出議案一覧|議案件名表|議案一覧|付議事件表)",lines[0]):return []
    result=[]
    for n,line in enumerate(lines[1:],1):
        m=re.fullmatch(r"([0-9]+)[.、]?(議案第[0-9]{1,4}号)(.+)",line)
        if not m or int(m[1])!=n or re.search("否決|可決|同意$|承認$|議案第|…",m[3]):return []
        result.append([m[2],m[3],""])
    return result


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
    return counted_rows(text) or short_list(page,text)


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


def meeting_text(value):
    """Accept paired era/calendar dates only when they agree."""
    def pair(match):
        if int(match[1])+2018!=int(match[2]):raise ValueError("year conflict")
        return "令和"+match[1]+"年"
    value=re.sub(r"令和([0-9]{1,2})年?\((20[0-9]{2})年?\)年?",pair,norm(value))
    return re.sub(r"年】([0-9]{1,2}月(?:通常)?会議)",r"年\1",value)


def context(page):
    return " ".join(norm(t) for t in [page.get("title",""),*page.get("heading",[]),*page.get("captions",[])])


def html_meeting(page):
    texts=[page.get("title",""),*page.get("heading",[]),*page.get("captions",[])]
    found={m for text in texts for m in re.findall(SESSION,meeting_text(text))}
    if len(found)>1:raise ValueError("ambiguous session")
    return next(iter(found),None)


def document(page,code,*,titles_only=False):
    if page.get("method")=="unreadable":raise ValueError("unreadable PDF")
    page=verified_scan(page)

    title=page.get("title","") if not page.get("pdf") else norm(page.get("text","")[:150])
    if page.get("pdf"):
        meetings=list(dict.fromkeys(re.findall(SESSION,meeting_text(title))))
    else:
        session=html_meeting(page) if page.get("tables") or re.search("議案|議決|採決|審議結果",title) else None
        meetings=[session] if session else []
    labelled=any(t and any(c in HEAD for c in t[0]) and any(c in NAME for c in t[0])
                 for t in page.get("tables",[]))
    if len(meetings)!=1 and labelled:raise ValueError("missing or ambiguous session")
    if len(meetings)!=1 or not (labelled or re.search("議案|議決|採決|審議結果",title)):return
    evidence=title if page.get("pdf") else context(page)
    if re.search(r"速報|結果(?:表)?(?:予[定想]|\(案\))",evidence):raise ValueError("provisional")
    if re.search("委員会|委員長|審査報告",evidence):
        raise ValueError("committee document")
    if page.get("more"):raise ValueError("pagination")
    session=meetings[0]
    year=int(re.search(r"\d+",session)[0])+(2018 if session.startswith("令和") else 0)
    if code in ("13107","13118"):
        months=set(re.findall(r"(?:令和\d+|20\d\d)年(\d{1,2})月",title))
        if len(months)!=1:return
        year-=int(next(iter(months)))<4
    if not 2022<=year<=NOW.year:return
    for table in page.get("tables", []):
        dated = {i for row in table[:5] for i, text in enumerate(row)
                 if re.fullmatch(r"(?:本会議)?(?:議決|採決|決定|議了|可決)(?:年月|月)?日",norm(text))}
        for row in table:
            for i,cell in enumerate(row):
                date = DECISION_DATE.match(norm(cell))
                if date and (i in dated or re.search("可決|否決|承認|認定|同意|撤回",cell)):
                    expected = year_of(date) - int(code in ("13107","13118") and int(date["month"]) < 4)
                    if expected != year:
                        raise ValueError("decision year conflict")
    rows=pdf_rows(page) if page.get("pdf") else parse_tables(page.get("tables",[]),titles_only=titles_only)
    if not rows:
        if page.get("pdf") or re.search("一覧|議決結果|審議結果|採決結果",title):
            raise ValueError("unreadable agenda")
        return
    if not page.get("pdf"):
        totals=[int(x) for x in re.findall(r"(?:全|合計)([0-9]+)件",evidence)]
        if totals and set(totals)!={len(rows)}:raise ValueError("HTML count")
    if len(rows)>600 or len(set(r[0] for r in rows))!=len(rows):raise ValueError("numbers")
    for number,name,result in rows:
        if not re.fullmatch(NUMBER,number) or not 5<=len(name)<=240 or not re.search("[一-龠]",name):
            raise ValueError("bad bill")
        if re.search(r"[<>\x00-\x1f�…]|\.\.\.|(?:PDF|ダウンロード|ファイルサイズ)",name,re.I):
            raise ValueError("truncated or link")
    if titles_only or page.get("office"):
        rows=[[number,title,""] for number,title,_ in rows]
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

def batch(raw,code,*,titles_only=False):
    result=[]
    for p in (part for page in complete_pages(raw,code) for part in split_sessions(page)):
        d=document(p,code,titles_only=titles_only)
        if d and p.get("method","").startswith("ocr-"):
            evidence=scan_evidence(p,raw)
            if not evidence or evidence[0]!=d["session"]:raise ValueError("OCR metadata conflict")
        if d:result.append(d)
    return result

CATALOG_KIND=re.compile(r"提出予定議案|議案等の?議決結果|議決結果|採決結果|審議結果|議案(?:等)?一覧|議案件名|提出議案|付議事件|審議案件|議案の概要")


def html_source(page):
    """Identify a complete official table page, without promoting individual rows."""
    if not page.get("tables") or page.get("more"):return None
    title=context(page)
    totals={int(x) for x in re.findall(r"(?:全|合計)([0-9]+)件",title)}
    if totals:
        try:
            if totals!={len(parse_tables(page["tables"],titles_only=True))}:return None
        except ValueError:return None
    if re.search(r"委員会|委員長|速報|審査報告|結果(?:表)?(?:予[定想]|\(案\))",title):return None
    kind=CATALOG_KIND.search(title)
    try:session=html_meeting(page)
    except ValueError:return None
    if not session or not kind:return None
    for t in page["tables"]:
        if not t:continue
        try:head,body=headers(t)
        except ValueError:continue
        if not NAME.intersection(head) or not body:continue
        if not all(len(row)==len(head) for row in body):return None
        if any(any(re.fullmatch(NUMBER,strip_attachment(c)) for c in row) for row in body):
            return session,kind[0]
    return None


def official_records(raw,code):
    # The publication unit here is the official file, independent of extracted rows.
    records=[]
    if code in ("13107","13118"):return records
    for page in complete_pages(raw,code):
        if not page.get("pdf"):
            parts=split_sessions(page)
            if len(parts)>1:continue
            identity=html_source(parts[0])
            if identity:
                session,kind=identity
                year=int(re.search(r"\d+",session)[0])+(2018 if session.startswith("令和") else 0)
                if 2022<=year<=NOW.year:
                    records.append(dict(year=year,url=page["url"],title=session+"・"+kind,
                                        topics="",checked=raw["checked"][:10]))
            continue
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

def replace_sources(ward,raw):
    """Repair verified 404s only if the new listing confirms every prior title."""
    from recovery import same_meeting
    w = copy.deepcopy(ward)
    known = {s["url"]:s for s in w["sources"]}
    for old,new in raw.get("replacements",{}).items():
        if old not in known or new in known:
            continue
        page = next((p for p in raw["pages"] if p["url"]==new), None)
        if not page or not same_meeting(known[old]["title"],page):
            continue
        doc = document(page,w["code"],titles_only=True)
        if not doc or doc["year"]!=known[old]["year"]:
            continue
        prior = [b for b in w["bills"] + w.get("titleIndex",[]) if b["source"]==old]
        rows = {(n,t) for n,t,_ in doc["rows"]}
        if any((norm(b["number"]),norm(b["name"])) not in rows or b.get("evidence")==old for b in prior):
            continue
        known[old]["url"]=new
        known[new]=known.pop(old)
        for b in prior:
            b["source"]=new
        w["changes"]=([dict(date=raw["checked"][:10],type="原典リンク更新",
                            title=known[new]["title"],url=new)] + w.get("changes",[]))[:30]
    return w


def supplement(ward, raw):
    """One entire file at a time, all rows validated, titles only."""
    from recovery import gaps
    code = ward["code"]
    if raw["code"] != code or raw["errors"] or raw["remaining"]:
        raise ValueError("incomplete")
    hosts = {urlsplit(u).netloc for u in CODES[code]}
    fiscal = code in ("13107", "13118")
    missing = gaps(ward, NOW.year - int(fiscal and NOW.month < 4))
    accepted = 0
    for page in raw.get("supplements", []):
        try:
            url = urlsplit(page["url"])
            if url.scheme!="https" or url.netloc not in hosts or url.username:
                raise ValueError("untrusted")
            docs = [document(p, code, titles_only=True) for p in split_sessions(page)]
            if not docs or not all(docs) or not any(d["year"] in missing for d in docs):
                continue
            if page.get("method","").startswith("ocr-"):
                proof = scan_evidence(page, raw)
                if not proof or proof[0]!=docs[0]["session"]:
                    continue
            updated = merge(copy.deepcopy(ward), docs, raw["checked"][:10])
            validate(updated, fiscal)
            if updated != ward:
                accepted += 1
                ward = updated
        except (ValueError, IndexError, KeyError, TypeError):
            continue
    return ward, accepted


def backfill(w,patch):
    """Append checked references and candidate titles without changing bill status."""
    for field in ("sources","guides"):
        if patch.get(field):
            w.setdefault(field,[]).extend(patch[field])
    for t in patch.get("titleIndex",[]):
        entries=w.setdefault("titleIndex",[])
        if t["number"]:
            prior=dict(t,number="")
            if prior in entries:entries.remove(prior)
        if t in entries:raise ValueError("duplicate backfill")
        entries.append(t)
    if "changes" in patch:w["changes"]=patch["changes"]
    w["checked"]=patch["checked"]
    validate(w,w["code"] in ("13107","13118"))
    return sort_ward(w)


def snapshot_overrides(snapshot):
    """Retire an override only when its exact replacement is in the pinned source."""
    saved=copy.deepcopy(snapshot.get("wards",{}))
    for code, hashes in json.loads((ROOT/"archive_baselines.json").read_text()).items():
        if code not in saved:continue
        def fingerprint(w):
            return hashlib.sha256(json.dumps(sort_ward(w),sort_keys=True).encode()).hexdigest()
        if fingerprint(saved[code])==hashes["before"]:
            base=json.loads((ROOT/code/"ward.json").read_text())
            if base["code"]!=code or fingerprint(base)!=hashes["after"]:
                raise ValueError("archive baseline mismatch "+code)
            validate(base,code in ("13107","13118"))
            del saved[code]
    return saved


def main(folder,portal,version,archive_only=False):
    state=portal/"updates.json"
    old=json.loads(state.read_text()) if state.exists() else {}
    if not state.exists() and (portal/"regions").exists():raise ValueError("missing previous snapshot")
    saved=snapshot_overrides(old)
    seed=json.loads((ROOT/"recovered.json").read_text())
    additions=json.loads((ROOT/"discovered.json").read_text())
    historical=[json.loads((ROOT/path).read_text()) for path in ("backfill.json","agenda_backfill.json","gap_backfill.json","supplement_backfill.json")]
    initial = old.get("recoveryBatch") != seed["date"]
    counts=Counter()
    stats=Counter()
    if len(CODES)!=1788:raise ValueError("incomplete registry")
    for code in CODES:
        path=ROOT/code/"ward.json"
        base=json.loads(path.read_text())
        w=sort_ward(saved.get(code,base))
        if w["code"]!=code:raise ValueError(code)
        if initial and code in seed["docs"]:
            docs = seed["docs"][code]
            refs = {s["url"]:s["year"] for s in w["sources"]}
            for d in docs:
                if refs.get(d["url"]) != d["year"] or any(r[2] for r in d["rows"]):
                    raise ValueError("unverified recovery batch")
            w = merge(copy.deepcopy(w),docs,seed["date"])
            validate(w, code in ("13107","13118"))
            saved[code] = w
            path.write_text(json.dumps(w,ensure_ascii=False,indent=2)+"\n")
        item=additions.get(code)
        if item and hashlib.sha256(json.dumps(w,sort_keys=True).encode()).hexdigest()==item["before"]:
            w=sort_ward(item["after"])
            if w["code"]!=code:raise ValueError("wrong discovery code")
            validate(w,code in ("13107","13118"))
            saved[code]=w
            path.write_text(json.dumps(w,ensure_ascii=False,indent=2)+"\n")
            stats["discovered"]+=1
        for batch_data in historical:
            entry=batch_data.get(code)
            if entry and hashlib.sha256(json.dumps(w,sort_keys=True).encode()).hexdigest()==entry["before"]:
                saved[code]=w=backfill(w,entry["patch"])
                path.write_text(json.dumps(w,ensure_ascii=False,indent=2)+"\n")
                stats["backfilled"]+=1
        if folder is None:
            if w.get("changes"):feed(w)
            counts["restored"]+=1
            continue
        raw={}
        before=copy.copy(counts)
        document_hold=False
        title_pass=False
        try:
            raw=json.loads((folder/(code+".json")).read_text())
            if raw.get("discovery"):
                from discovery import apply_discovery
                new, docs, records = apply_discovery(w,raw), [], []
            elif archive_only:
                new, docs, records = w, [], []
            else:
                records=official_records(raw,code)
                new=add_records(replace_sources(w,raw),records)
                try:
                    docs=batch(raw,code)
                    new=merge(copy.deepcopy(new),docs,raw["checked"][:10])
                except ValueError as exc:
                    document_hold=True
                    docs=[]
                    # Only the decision column is optional for name indexing.
                    # Re-check all pages and rows from scratch. Do not downgrade existing bills.
                    if str(exc) in ("unknown decision","unclear decision header","committee vote","inconsistent result"):
                        try:
                            names=batch(raw,code,titles_only=True)
                            new=merge(copy.deepcopy(new),names,raw["checked"][:10])
                            docs=names
                            title_pass=bool(names)
                        except ValueError:
                            pass
                    if not docs and not records:raise
                    print(code,"bill extraction held")
            new, accepted = (new,0) if raw.get("discovery") else supplement(new, raw)
            stats["extraAccepted"] += accepted
            stats.update(raw.get("recovery",{}))
            validate(new, code in ("13107","13118"))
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
        if raw.get("discovery"):
            errors=[("",k) for k,n in errors.items() for _ in range(n)]
        metrics=dict(pages=len(pages),errors=len(errors),remaining=int(raw.get("remaining",False)),
                     merged=sum(bool(p.get("merged")) for p in pages),
                     grid=sum(bool(p.get("grids")) for p in pages),
                     ocr=sum(p.get("method")=="ocr-consensus" for p in pages),
                     ocr_source=sum(bool(scan_evidence(p,raw)) for p in pages),
                     ocr_review=sum(p.get("method") in ("ocr-review","ocr-reference") for p in pages),
                     unreadable=sum(p.get("method")=="unreadable" for p in pages),
                     ocr_hold=sum(p.get("method")=="unreadable" for p in pages)+sum("OCR" in err or "scan over" in err for _,err in errors),
                     restricted=sum("robots" in err or "deferred" in err for _,err in errors),
                     bill_hold=int(document_hold),titles_only=int(title_pass))
        if code.endswith("000"):
            from frontier import audit,reconcile
            records=reconcile(w,pages)
            for offset in range(0,len(records),50):
                print("REGISTER",code,json.dumps(records[offset:offset+50],ensure_ascii=False))
            print("ARCHIVE",code,json.dumps(dict(years=audit(w,NOW.year-5,NOW.year-1),
                pending=raw.get("remaining",0),failureKinds=raw.get("errors",{}) if raw.get("discovery") else {}),ensure_ascii=False))
        stats.update(metrics)
        outcome=next(iter(counts-before))
        print("COUNCIL",code,outcome,json.dumps(metrics,separators=(",",":")))
        if code in saved:
            path.write_text(json.dumps(w,ensure_ascii=False,indent=2)+"\n")
        if w.get("changes"):feed(w)
    snapshot=dict(version=version,recoveryBatch=seed["date"],period=[NOW.year,NOW.month>=4],wards=saved)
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
    saved=snapshot_overrides(json.loads(state.read_text()))
    for code,w in saved.items():
        if code not in CODES or w["code"]!=code:raise ValueError("invalid previous snapshot")
        (ROOT/code/"ward.json").write_text(json.dumps(sort_ward(w),ensure_ascii=False,indent=2)+"\n")

if __name__=="__main__":
    if sys.argv[1]=="restore":restore(Path(sys.argv[2]))
    else:main(None if sys.argv[1]=="rebuild" else Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],"--archive" in sys.argv)
