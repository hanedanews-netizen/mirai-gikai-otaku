from pathlib import Path
import tempfile,re
from documents_scan import command,clean

def inspect_pdf(data,label,context):
    if not data.rstrip().endswith(b"%%EOF"):raise ValueError("truncated")
    with tempfile.TemporaryDirectory() as tmp:
        f=Path(tmp)/'agenda.pdf'
        f.write_bytes(data)
        pages=re.search(r'^Pages:\s+(\d+)',command(['pdfinfo',str(f)]),re.M)
        if not pages or not 1<=int(pages[1])<=120:raise ValueError("page limit")
        text=command(['pdftotext','-layout',str(f),'-'])
        if text.count('\f')!=int(pages[1]) or len(text)>800000:raise ValueError("incomplete")
        out=dict(pdf=True,pageCount=int(pages[1]),method="text",text=text)
        if int(pages[1])<=14 and re.search("議案|議決|採決|議事件|付議",clean(text[:900])):
            out['rawOrder']=command(['pdftotext','-raw',str(f),'-'])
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
