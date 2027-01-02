"""Read complete, individually bounded agenda items without inferring a vote."""
from collections import Counter
import re

from archive_titles import BILL, END, explicit_year, valid_name
from integrity import normalize, MEETING, year_of

DATE = r"(?:(?:令和\d{1,2}年|20\d{2}年)?\d{1,2}月\d{1,2}日|(?:R|令和)?\d{1,2}\.\d{1,2}\.\d{1,2})"
RESULT = r"(?:(?:全会一致|賛成多数|全員賛成|賛成全員)で?)?(?:原案)?(?:可決|否決|同意|承認|認定|撤回|継続審査)"
STOP = re.compile(r"議案第|議第\d+号|第\d+号議案|議案番号|議決|日程第|^(?:の|を|が|について|する|に係る|及び|に関する|、|[.0-9])|委員長報告|採決|説明|質疑|付託|専決第|議員派遣|[●○◎◇◆…△×〃※。]|\.{2}|(?:市長|町長|村長|知事)提出|\d+月\d+日|令和\d+年(?!度)")
DECISION = re.compile(r"^("+BILL.pattern+r")(.{5,190}?)(?:(?:町|市|村|区)長|知事)?("+DATE+r")?("+RESULT+r")(?:全会一致|賛成多数|全員賛成|\(全会一致\))?$")
SCHEDULE = re.compile(r"^(?:日程)?第(\d{1,3})[.、:]?("+BILL.pattern+r")(.{5,190}?)$")
NEXT = re.compile(r"^(?:日程)?第(\d{1,3})(?![\d号回条年月項])")
MOTION = re.compile(r"(?:日程第\d+[.、]?)?("+BILL.pattern+r")[「『]([^」』。]{5,190})[」』]を(?:議題|上程|採決|討論)")
REJECT = re.compile("一部抜粋|速報|予告|提出予定|審議予定|審議会|教育委員会会議|特別委員会記録|委員会会議録|広報|議会だより|賛否が分かれ|模擬議会|議案募集|訂正前|平成")


def clean_title(s):
    return valid_name(s) and END.search(s) and not STOP.search(s)


def evidence(page):
    if not page.get("pdf") or page.get("method")!="text" or page.get("more"):return
    text=page["text"]
    if text.count("\f")!=page.get("pageCount") or not text.rstrip(" \r\n").endswith("\f"):return
    label=normalize(page.get("label",""))
    header=normalize(text[:360])
    if REJECT.search(header+label) or "�" in text:return
    if not re.search("議決|審議結果|議事日程|定例会|臨時会|議案一覧|採決結果|定例議会|臨時議会",header+label):return
    years=explicit_year(header)|explicit_year(label)
    if len(years)!=1:return
    year=next(iter(years))
    flat=normalize(text)
    if any(year_of(m)!=year for m in MEETING.finditer(flat)):return
    raw=page.get("rawOrder","")
    found={}
    def accept(n,name):
        # Some decision registers put the date between number and title.
        stamp=re.match(r"R(\d{1,2})[.](\d{1,2})[.](\d{1,2})(?!\d)",name)
        if stamp:
            from datetime import date
            if not re.search(r"議案番号議決年月日(?:議)?件名",header):
                return
            try:
                if date(int(stamp[1])+2018,int(stamp[2]),int(stamp[3])).year!=year:
                    return
            except ValueError:
                return
            name=name[stamp.end():]
        if not clean_title(name):return
        if any(abs(2018+int(y)-year)>1 for y in re.findall(r"令和(\d+)年度",name)):return
        found.setdefault(n,set()).add(name)
    # Quoted motions must be corroborated by the same bill and name elsewhere.
    if "議長" in flat:
        for m in MOTION.finditer(flat):
            n,title=m.groups()
            if n+title in flat:accept(n,title)
    if raw and raw.count("\f")==page["pageCount"] and "�" not in raw:
        lines=[normalize(v) for v in raw.splitlines() if v.strip()]
        # Every accepted item has both a left and a right boundary, and a second
        # exact reading in layout order. Never append an arbitrary continuation.
        ids=Counter(BILL.findall(flat))
        if ids!=Counter(BILL.findall(normalize(raw))):return
        for i,line in enumerate(lines):
            if not BILL.search(line):continue
            schedule=SCHEDULE.fullmatch(line)
            if schedule and "議事日程" in header and i+1<len(lines):
                seq,n,name=schedule.groups()
                nxt=NEXT.match(lines[i+1])
                if nxt and int(nxt[1])==int(seq)+1 and ids[n]==1 and n+name in flat:
                    accept(n,name)
            if not BILL.match(line):continue
            for j in range(i+1,min(i+6,len(lines))+1):
                if j>i+1 and BILL.search(lines[j-1]):break
                match=DECISION.fullmatch("".join(lines[i:j]))
                if not match:continue
                n,name,day,result=match.groups()
                if ids[n]!=1 or not clean_title(name):break
                if day:
                    dy=explicit_year(day)
                    if "." in day:dy={2018+int(re.search(r"\d+",day)[0])}
                    if dy and dy!={year}:break
                elif not re.search("議決|審議結果|採決結果",header+label):break
                # A date or vote can sit in the middle of a wrapped cell.
                start=flat.index(n)
                part=flat[max(0,start-210):start+300]
                if result not in part or (day and day not in part):break
                stripped=part.replace(result,"").replace(day or "","").replace(n,"")
                if n+name in part or name in stripped:
                    accept(n,name)
                break
    if not found or any(len(items)!=1 for items in found.values()):return
    rows=[[n,next(iter(items)),""] for n,items in found.items()]
    return dict(url=page["url"],year=year,session=f"{year}年議会資料",rows=rows)


def recorded_tables(page):
    """Treat each complete, explicitly labelled proposal table as a record set."""
    from daily import HEAD, NAME, NUMBER, strip_attachment
    from integrity import DATE as FULL_DATE
    title=normalize(page.get("title",""))
    if page.get("pdf") or page.get("more") or not re.search("議案|議決|定例|臨時|審議結果",title):return
    if REJECT.search(title) or re.search(r"委員会|予定|案内|予告|(?:全|合計)\d+件",title+"".join(page.get("captions",[]))):return
    fixed=explicit_year(title)
    if len(fixed)>1:return
    sessions=set(page.get("table_sessions",[]))-{""}
    if len(sessions)>1:return
    if any(re.search("委員会審査|委員長報告|審査報告|速報|提出予定",s) for s in page.get("heading",[])):return
    number_heads=HEAD|{"議題番号","事件番号","市長提出議案","議員提出議案","町長提出議案","村長提出議案","知事提出議案","区長提出議案"}
    year_set=set()
    all_rows=[]
    for t in page.get("tables",[]):
        if not t:continue
        h=t[0]
        numbers=[i for i,x in enumerate(h) if x in number_heads]
        names=[i for i,x in enumerate(h) if x in NAME|{"案件"}]
        dates=[i for i,x in enumerate(h) if x in {"提出日","提出年月日","議決年月日","議決日","採決年月日","採決日"}]
        if len(numbers)!=1 or len(names)!=1 or len(dates)>1 or len(t)<2:continue
        if not dates and not (fixed and re.search("定例|臨時|議決結果",title)):continue
        rows=[]
        for r in t[1:]:
            if r==h:continue
            if len(r)!=len(h):break
            n=strip_attachment(r[numbers[0]])
            name=strip_attachment(r[names[0]])
            if re.fullmatch(r"(?:請願|陳情|報告|承認|同意|認定|指定|諮問|決議|意見書)第\d+号",n):continue
            if not (re.fullmatch(NUMBER,n) or re.fullmatch(r"(?:市|町|村|区|県)議第\d+号",n)):break
            if not valid_name(name) or re.search(r"[<>…]|【|説明資料|ダウンロード|別添|ファイル|提案理由|。",name):break
            dy=set(fixed)
            if dates:
                stamp=r[dates[0]]
                m=FULL_DATE.fullmatch(stamp)
                if m:dy.add(year_of(m))
                elif not re.fullmatch(r"\d+月\d+日",stamp):break
            if len(dy)!=1:break
            rows.append((n,name,dy.pop()))
        else:
            for n,name,y in rows:
                year_set.add(y)
                all_rows.append([n,name,""])
    if not all_rows or len(all_rows)>600 or len(year_set)!=1:return
    if len(set(r[0] for r in all_rows))!=len(all_rows):return
    year=year_set.pop()
    if any(year_of(m)!=year for s in sessions for m in MEETING.finditer(s)):return
    return dict(year=year,url=page["url"],session=str(year)+"年議会資料",rows=all_rows)
