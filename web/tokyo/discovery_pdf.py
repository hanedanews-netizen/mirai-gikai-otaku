from pathlib import Path
import tempfile,re
from documents_scan import command,clean

def inspect_pdf(data,label,context):
    if not data.rstrip().endswith(b"%%EOF"):raise ValueError("truncated")
    with tempfile.TemporaryDirectory() as tmp:
        f=Path(tmp)/'agenda.pdf'
        f.write_bytes(data)
        pages=re.search(r'^Pages:\s+(\d+)',command(['pdfinfo',str(f)]),re.M)
        # Long plenary records still use the same subprocess, byte and completeness limits.
        limit=240 if re.search("会議録|議事録",label) else 120
        if not pages or not 1<=int(pages[1])<=limit:raise ValueError("page limit")
        text=command(['pdftotext','-layout',str(f),'-'])
        if text.count('\f')!=int(pages[1]) or len(text)>800000:raise ValueError("incomplete")
        if int(pages[1])<=12 and len(clean(text))<30 and re.search("議案|議決|採決|審議結果",label):
            from documents_scan import read_pdf
            return dict(read_pdf(data,label),pdf=True)
        out=dict(pdf=True,pageCount=int(pages[1]),method="text",text=text)
        if "議会だより" in clean(text[:2000]) and "提案された議案" in clean(text[:2000]):
            from council_register import vertical_columns
            out["rawOrder"]=command(["pdftotext","-raw",str(f),"-"])
            out["columns"]=vertical_columns(command(["pdftotext","-f","1","-l","6","-bbox",str(f),"-"]))
        if int(pages[1])<=14 and re.search("議案|議決|採決|議事件|付議",clean(text[:900])):
            out['rawOrder']=command(['pdftotext','-raw',str(f),'-'])
            if re.search(r"議案等?番号|議決結果|議案件名|番号.{0,15}(?:件名|議案名|議案等)",clean(text[:650])):
                import subprocess, json, sys, documents_scan
                with documents_scan.CPU:
                    try:
                        out["grids"]=json.loads(command([sys.executable,documents_scan.__file__,str(f)],25))
                    except (subprocess.SubprocessError,ValueError):
                        out["grids"]=[]
        return out


def agreement(page):
    """Only accept intact, independently matching numbered rows in both text orders."""
    from integrity import MEETING, normalize
    number=r"(?:議案|発議|報告|同意|認定|承認|諮問|議発|議員提出議案)第\d+号"
    def extract(text):
        flat=normalize(text)
        sessions=set(m[0] for m in MEETING.finditer(flat))
        if len(sessions)!=1 or not MEETING.search(flat[:100]):return
        if not re.search(r"議案番号(?:件名|議案名)議決(?:年月|月)?日",flat[:200]):return
        if re.search(r"委員会審査結果|一部抜粋|賛否が分かれ|速報",flat):return
        pairs=[]
        for line in text.splitlines():
            m=re.fullmatch("("+number+r")(.{5,160}?)(?:令和\d+年)?\d+月\d+日(?:原案)?(?:可決|同意|否決|承認|認定|採択|不採択|撤回|継続審査|適任)",normalize(line))
            if not m:continue
            if not re.search("件|について|条例|予算|こと|規約|に関する意見書|決議案",m[2][-5:]):return
            if re.search("第?\\d+号$|月日|結果",m[2]):return
            pairs.append(list(m.groups()))
        if not pairs or re.findall(r"第\d+号",flat)!=[re.search(r"第\d+号",n)[0] for n,_ in pairs]:return
        return sessions.pop(),pairs
    result=extract(page['rawOrder'])
    if result and result==extract(page['text']):
        session,pairs=result
        return dict(title=session+"議案一覧",url=page['url'],tables=[[["議案番号","件名"],*pairs]])
    return page


def ordered_table(page):
    """Confirm complete numbered bill rows across two Poppler text orders."""
    from integrity import normalize, MEETING, DATE, year_of
    raw = normalize(page.get("rawOrder", ""))
    layout = normalize(page["text"])
    if not raw or "�" in raw + layout or page.get("pageCount", 0)>14:
        return page
    header = re.compile(r"(?:議案等?番号|提案番号)(?:件名|議案名|議件名)(?:議決|採決|審議|議了|結果)")
    if not header.search(raw[:350]) or not header.search(layout[:350]):
        return page
    if re.search("一部抜粋|速報|委員会審査結果|賛否が分かれ|議会だより|審査報告書", raw[:300]):
        return page
    # The label on the direct official link may supply the session, never a fiscal year in a bill.
    evidence = [raw[:160],layout[:160],normalize(page.get("label",""))]
    meetings = {m[0] for s in evidence for m in MEETING.finditer(s)}
    if len(meetings)!=1:return page
    session = meetings.pop()
    if any(m[0]!=session for m in MEETING.finditer(raw)):return page
    year = year_of(MEETING.fullmatch(session))
    if any(year_of(d)!=year for d in DATE.finditer(raw)):return page
    number = re.compile(r"(?:議員提出議案|議案|議)第[0-9]{1,4}号|第[0-9]{1,4}号議案")
    ids = number.findall(raw)
    if not ids or ids!=number.findall(layout) or len(ids)!=len(set(ids)):return page
    # Remove only explicit voting/date fields to check that the title belongs to this number.
    tail = re.compile(r"(?:(?:令和\d+年|20\d\d年)?\d{1,2}月\d{1,2}日|〃|賛成多数|賛成全員|全員賛成|全会一致|(?:原案)?(?:可決|否決|同意|承認|認定|撤回|継続審査))")
    rows=[]
    for i,n in enumerate(ids):
        part = raw.split(n,1)[1][:300]
        m = tail.search(part)
        if not m:return page
        name = part[:m.start()]
        if not 5<=len(name)<=200 or not re.search(r"(?:条例案?|の件|について|こと|予算案?|規約|決議案|意見書案?|[)」])$",name):return page
        if (name.count("(")!=name.count(")") or re.search(r"第\d+号(?![)])|議案番号|結果|賛否|出席|委員長報告|\*|※",name)):return page
        segment = layout.split(n,1)[1]
        if i+1<len(ids):segment=segment.split(ids[i+1],1)[0]
        # A line wrapped across the number column can start before the number.
        if not segment.startswith(name) and not tail.sub("",segment[:420]).startswith(name):return page
        rows.append([n,name])
    return dict(title=session+"議案一覧",url=page["url"],tables=[[["議案番号","件名"],*rows]])


def grid_agreement(page):
    """Require every numbered bill in the PDF to match an intact pair of grid cells."""
    from integrity import normalize,MEETING,DATE,year_of
    from daily import HEAD, NAME
    if not page.get("grids") or not page.get("rawOrder"):return page
    raw=normalize(page["rawOrder"])
    text=normalize(page["text"])
    if re.search("速報|委員会審査結果|賛否が分かれ|一部抜粋|議会だより|�",raw+text):return page
    meetings={m[0] for s in (raw[:180],text[:180],page.get("label","")) for m in MEETING.finditer(s)}
    if len(meetings)!=1:return page
    session=meetings.pop()
    if any(m[0]!=session for m in MEETING.finditer(raw)):return page
    year=year_of(MEETING.fullmatch(session))
    if any(year_of(d)!=year for d in DATE.finditer(raw)):return page
    rows=[]
    columns=None
    pattern=r"(?:議員提出議案|議案|議)第\d+号|第\d+号議案"
    for t in page["grids"]:
        for r in t:
            if set(r)&HEAD and set(r)&NAME:
                ns=[i for i,x in enumerate(r) if x in HEAD]
                ts=[i for i,x in enumerate(r) if x in NAME]
                if len(ns)!=1 or len(ts)!=1:return page
                columns=ns[0],ts[0],len(r)
                continue
            if not columns or len(r)!=columns[2]:return page
            n,name=r[columns[0]],r[columns[1]]
            if not re.fullmatch(pattern,n):continue
            if not name or raw.count(n+name)!=1 or name.count("(")!=name.count(")"):return page
            rows.append([n,name])
    ids=[r[0] for r in rows]
    if not rows or sorted(ids)!=sorted(re.findall(pattern,raw)) or sorted(ids)!=sorted(re.findall(pattern,text)):return page
    return dict(title=session+"議案一覧",url=page["url"],tables=[[["議案番号","件名"],*rows]])
