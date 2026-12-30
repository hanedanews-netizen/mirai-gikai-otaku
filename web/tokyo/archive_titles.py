"""Recover title-only records from fully dated council tables and explicit filing forms."""
import re
from integrity import normalize, DATE, year_of

UNSAFE = re.compile(r"速報|委員会審査|委員長報告|審査報告|教育委員会会議|予定|一部抜粋|議案の例|議会だより|一般質問|議案募集|請願一覧|審議会|協議会|予算特別委員会")
BAD = re.compile(r"委員長報告|審査結果|可決|否決|原案同意|賛成多数|PDF|ファイルサイズ|ダウンロード|[<>…�]|\.\.\.|議案番号|議決年月日|付託先|採決結果|\x00",re.I)


def valid_name(value):
    return (5<=len(value)<=220 and re.search("[一-龥]",value) and not BAD.search(value)
            and value.count("(")==value.count(")") and value.count("「")==value.count("」"))


def dated_table(page):
    """Use a full decision date per row when a council publishes no standard session header."""
    from daily import HEAD,NAME,NUMBER,strip_attachment
    from integrity import MEETING
    title=normalize(page.get("title",""))
    if page.get("pdf") or page.get("more") or not re.search("議決|審議結果|採決|定例会|臨時会|議案",title):return
    if UNSAFE.search(title) or re.search(r"委員会|速報|審査報告|(?:全|合計)\d+件", title+"".join(page.get("captions",[]))):return
    years=set()
    pairs=[]
    for t in page.get("tables",[]):
        if not t:continue
        h=t[0]
        if not set(h)&HEAD or not set(h)&NAME:
            if re.search(r"議案第\d+号|第\d+号議案",str(t)):return
            continue
        cols=[]
        for field in (HEAD,NAME,{"議決年月日","採決年月日","議決日","本会議議決年月日"}):
            idx=[i for i,x in enumerate(h) if x in field]
            if len(idx)!=1:return
            cols.append(idx[0])
        for row in t[1:]:
            if row==h:continue
            if len(row)!=len(h):return
            n,name,d=(strip_attachment(row[i]) for i in cols)
            if re.fullmatch(r"(?:報告|認定|陳情|承認|請願|同意|諮問)第\d+号",n):continue
            m=DATE.fullmatch(d)
            if not m or not re.fullmatch(NUMBER,n) or not valid_name(name):return
            years.add(year_of(m))
            pairs.append([n,name,""])
    if not pairs or len(pairs)>600 or len(years)!=1 or len({r[0] for r in pairs})!=len(pairs):return
    year=years.pop()
    if any(year_of(m)!=year for m in MEETING.finditer(title)):return
    if any(2018+int(y)!=year for y in re.findall(r"令和(\d+)年(?!度)",title)):return
    if any(int(y)!=year for y in re.findall(r"(20\d\d)年(?!度)",title)):return
    return dict(year=year,url=page['url'],session=str(year)+"年議決資料",rows=pairs)


def filing(page):
    """Accept a dated, single numbered proposal with an explicit act of submission."""
    from daily import NUMBER
    raw=page.get("rawOrder","")
    layout=normalize(page.get("text",""))
    first=normalize(raw.split("\f")[0])
    if not raw or UNSAFE.search(first[:100]) or "�" in raw+layout:return
    m=re.match(r"("+NUMBER+r")(.{5,180}?)(?:上記の?議案を|上記の?とおり|上記の?件につき|以上の?とおり|地方自治法第)",first)
    if not m:return
    number,name=m.groups()
    if not valid_name(name) or not re.search(r"(?:条例案?|の件|について|決議案|意見書案?)$",name):return
    if not layout.startswith(number+name) or re.search(r"\n[ぁ-ん]{1,6}\s*\n",raw[:200]):return
    if len(re.findall(r"(?:議案第\d+号|第\d+号議案)",normalize(raw)))!=1:return
    start=first[m.end():m.end()+220]
    if not re.search(r"提出(?:いたします|する|します)",start) or "提出者" not in start:return
    dates={year_of(d) for d in DATE.finditer(start)}
    if len(dates)!=1:return
    year=dates.pop()
    if re.search(r"第[0-9]+号|提出者|議長|様|議会議員|\d+月\d+日|上記",name):return
    return dict(year=year,url=page['url'],session=str(year)+"年提出議案",rows=[[number,name,""]])


BILL = re.compile(r"議案第\d{1,4}号|第\d{1,4}号議案|議第\d{1,4}号")
END = re.compile(r"(?:条例案?|予算案?|の件|について|規約の変更|規約の一部変更|を求めること|に関すること|の指定|の認定|の廃止|の締結|の取得|の選任|の任命|の推薦|の変更|意見書案?|決議案?|補正予算\((?:補正)?第?\d+[号回]\)(?:案)?|について\([^()]{2,80}\))$")
VOTE = re.compile(r"(?:(?:全会一致|全員賛成|賛成多数|賛成全員)で?)?(?:原案)?(?:可決|否決|同意|承認|認定|撤回|議決|継続審査)(?:\((?:全会一致|賛成多数|全員賛成)\))?$")
DAY = re.compile(r"(?:(?:令和\d{1,2}年|20\d\d年)?\d{1,2}月\d{1,2}日|(?:R|令和)?\d{1,2}\.\d{1,2}\.\d{1,2}|〃{1,3})$")
META = re.compile(r"(?:全会一致|賛成多数|全員賛成|別冊|(?:市長|町長|村長|知事)提出|\((?:市長|町長|村長|知事)提出\)|[○〇●◎△×欠-]{4,})$")
YEAR_TAG = re.compile(r"(?:令和(\d{1,2})|(20\d\d))年(?!度)")


def explicit_year(s):
    return {int(a)+2018 if a else int(b) for a,b in YEAR_TAG.findall(s)}


def numbered_lines(page):
    """Title-only extraction. Reject a list if any bill cannot be aligned in both PDF readings."""
    raw=page.get("rawOrder","")
    flat=normalize(raw)
    other=normalize(page.get("text",""))
    label=normalize(page.get("label",""))
    header=other[:180]
    if not flat or "�" in flat+other or UNSAFE.search(header[:70]+label):return
    if re.search("会議録|議事録|だより|議会報|広報|付託委員会一覧|委員会審査|議員別|賛否の分かれ",header+label):return
    if not re.search("議事日程|議案一覧|議案番号|議決|審議結果|提出議案|付議事件|採決|定例会|臨時会",header+label):return
    ids=BILL.findall(flat)
    if not ids or len(ids)>400 or len(set(ids))!=len(ids) or ids!=BILL.findall(other):return
    years=explicit_year(label+header)
    dates=set()
    rows=[]
    lines=[normalize(line) for line in raw.splitlines() if line.strip()]
    for i,line in enumerate(lines):
        match=BILL.match(re.sub(r"^(?:日程)?第?\d+(?=議案第|第\d+号議案|議第)","",line))
        if not match:continue
        n=match[0]
        value=line.split(n,1)[1].removeprefix("◇")
        # Wrapped names end at a date, vote, or the next clearly marked agenda item.
        for part in lines[i+1:i+5]:
            if DAY.search(value) or VOTE.search(value) or META.search(value) or re.match(r"(?:日程)?第\d+|(?:議案|議|報告|発議|承認|陳情|請願|同意|認定|専決|諮問)第\d+号",part):break
            if END.search(value) and not (DAY.match(part) or VOTE.match(part)):return
            value+=part
        tail=VOTE.sub("",META.sub("",value))
        dated=DAY.sub("",tail)
        name=META.sub("",dated)
        # A leading decision date belongs to a separate column. Defer to
        # agenda_evidence, which checks both the header and the calendar.
        if re.match(r"R\d{1,2}\.\d{1,2}\.\d{1,2}",name):return
        short=re.search(r"(?:R|令和)?(\d{1,2})\.\d{1,2}\.\d{1,2}$",tail)
        if short and 2018+int(short[1]) not in years:return
        if not valid_name(name) or not END.search(name) or n+name not in other:return
        if re.search(r"^[、。:・(]|対する修正|賛成|反対|議案第|提出者|議決|日程第|第\d+号(?!\))|決定通知|^及び|^に対|[○◯●◎△×]|\.{2}|〃|、|。",name):return
        dates.update(explicit_year(value[len(name):]))
        rows.append([n,name,""])
    if [x[0] for x in rows]!=ids:return
    if len(years|dates)!=1 or (not years and len(dates)!=1):return
    year=(years|dates).pop()
    if any(int(y)+2018 not in (year-1,year,year+1) for _,name,_ in rows for y in re.findall(r"令和(\d+)年度",name)):return
    if any(int(n)!=len(rows) for n in re.findall(r"(?:議案計|議案合計|議案全)(\d+)件",flat)):return
    return dict(year=year,url=page["url"],session=str(year)+"年議案資料",rows=rows)


def minutes(page):
    """Require the complete numbered order of business and a second occurrence in the minutes."""
    if not page.get('pdf') or page.get('method')!='text':return
    text=page.get("text","")
    if text.count("\f")!=page.get("pageCount") or not text.rstrip(" \r\n").endswith("\f"):return
    header=normalize(text[:9000])
    if not re.search("議事日程|本日の会議に付した事件",header):return
    if re.search("委員会会議録|速記未定稿|速報|議会だより|模擬議会|協議会|平成|�",header[:200]+page.get('label','')):return
    flat=normalize(text)
    if "�" in flat:return
    start=re.search("議事日程|本日の会議に付した事件",header)
    section=flat[start.end():start.end()+20000]
    end=re.search(r"(?:本日の)?会議に付した事件|出席議員|欠席議員|説明のため|職務のため|○議長|出席した議員|議会事務局職員",section)
    if not end:return
    body=section[:end.start()]
    later=flat[start.end()+end.end():]
    if not BILL.search(body) or not re.search("定例会|臨時会|定例議会|臨時議会|本会議",header[:600]+page.get('label','')):return
    years=explicit_year(header[:280])|explicit_year(body[:100])|explicit_year(page.get("label",""))
    if len(years)!=1:return
    year=years.pop()
    # Stop at the next agenda item rather than at the first physical line.
    item=re.compile(r"(?:日程)?第(\d{1,3})(?![0-9号回年月条項目])("+BILL.pattern+r")")
    rows=[]
    for m in item.finditer(body):
        n=m[2]
        rest=body[m.end():]
        name=re.split(r"(?:日程)?第\d+(?![0-9号回年月条項目])",rest,1)[0]
        name=re.sub(r"(?:[・.·…]{2,}\d*(?:~\d+)?|[○●◎◇]|[-―ー]+\d+[-―ー]+)$","",name)
        name=META.sub("",name)
        if (not valid_name(name) or not END.search(name) or
            re.search(r"^[にをの、。(]|総文付託|報告第|議案第|日程第|市長提出|町長提出|村長提出|説明|[○◆△◇◎]|[・.·]{2}|。",name)):return
        if n+name not in later.replace("「","").replace("」",""):return
        rows.append([n,name,""])
    if not rows or [n for n,_,_ in rows]!=BILL.findall(body) or len(set(r[0] for r in rows))!=len(rows):return
    if any(int(y)+2018 not in (year-1,year,year+1) for _,name,_ in rows for y in re.findall(r"令和(\d+)年度",name)):return
    return dict(year=year,url=page["url"],session=str(year)+"年会議録・議事日程",rows=rows)


def duplicate_alias(ward, docs):
    """Hold overlapping lists whose bill number formatting differs across sources."""
    refs={s["url"]:s["year"] for s in ward["sources"]}
    def signature(y,n,t):
        return (y,tuple(re.findall(r"\d+",normalize(n))),
                normalize(t).removesuffix("について").removesuffix("案"))
    known={}
    for t in ward["bills"]+ward.get("titleIndex",[]):
        key=signature(refs[t["source"]],t["number"],t["name"])
        known.setdefault(key,set()).add((normalize(t["number"]),normalize(t["name"])))
    for doc in docs:
        for n,name,_ in doc["rows"]:
            identities=known.setdefault(signature(doc["year"],n,name),set())
            pair=(normalize(n),normalize(name))
            if identities and pair not in identities:return True
            identities.add(pair)
    return False
