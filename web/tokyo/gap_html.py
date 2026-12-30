"""Title-only evidence from council HTML. Never interpret a vote column."""
import re
from datetime import date
from urllib.parse import urlsplit

from archive_titles import END, UNSAFE, explicit_year, valid_name
from integrity import normalize


NUMBER = re.compile(r"(?:議員提出|[定臨][県市府都道])?第[0-9]{1,4}号議案|"
                    r"(?:(?:議員|市長|区長|知事|町長|村長)?(?:提出)?議案|議|議提|議発|発議案|発議|[市町村県]議)第[0-9]{1,4}号")
SESSION = re.compile(r"定例会|臨時会|定例議会|臨時議会|本会議|通常会議")
CONTEXT = re.compile(r"議案|議決|議会の結果|会議の結果|審議結果|採決")
BLOCK = re.compile(r"模擬|子ども|こども|審査報告|委員会(?!事務局)|一般質問|広報|未定稿|訂正前|一部抜粋|"
                   r"採決予定|非公式|令和元年|平成|議会だより|議会報|(?:全|合計)\d+件|�")
BAD = re.compile(r"^(?:会期|議案(?:一覧|名|等|第)|日程|議決|※|別紙)|結果一覧|原案(?:承認|認定)|議案第\d+号|"
                 r"全員賛成|賛否|賛成(?:全員|少数)|継続審査|提出年月日|概要説明|提出者|提案理由|説明資料|"
                 r"全会一致|原案同意|原案撤回|異議なし|議決日|閉会中|議会資料|本文の表示|ファイル|添付|リンク|\.pdf|○|×|[。※【】]|[、・:_]$",re.I)
DATE_COLUMN = re.compile(r"(?:提出|議決|採決|発議)(?:年月日|月日|日)(?:\((?:令和\d{1,2}|20\d\d)年\))?")
ATTACH = re.compile(r"[\[(]PDF(?:形式|ファイル)?[:・/]?[0-9.,]+(?:キロバイト|メガバイト|KB|MB)[\])]$",re.I)


def _title(value, year):
    if not valid_name(value) or BAD.search(value):
        return False
    if "契約の一部変更" not in value and any(abs(int(y)+2018-year)>1 for y in re.findall(r"令和(\d{1,2})年度",value)):
        return False
    return True


def _calendar_year(stamp, year):
    # A missing date can only be used with an independently dated session.
    m=re.fullmatch(r"(?:(?:令和(\d{1,2})|(20\d\d))年)?(\d{1,2})月(\d{1,2})日",stamp)
    if m:
        y=int(m[1])+2018 if m[1] else int(m[2] or year)
        return date(y,int(m[3]),int(m[4])).year
    m=re.fullmatch(r"R(\d{1,2})[./](\d{1,2})[./](\d{1,2})",stamp)
    if m:
        return date(int(m[1])+2018,int(m[2]),int(m[3])).year
    raise ValueError("unresolved date")


def _table(grid, year, dated_session, repeated):
    from daily import HEAD, NAME
    if not grid or not grid[0]:
        return
    width=len(grid[0])
    if any(len(r)!=width for r in grid):
        raise ValueError("ragged")
    # Some voting grids put each bill in a column and parties in the rows.
    if grid[0][0]=="議案番号" and any(r[0] in NAME for r in grid[1:]):
        grid=list(map(list,zip(*grid)))
    while grid and len(set(grid[0]))==1 and len(grid[0])>1:
        if not SESSION.search(grid[0][0]) or explicit_year(grid[0][0])!={year}:
            return
        grid=grid[1:]
    if not grid:
        return
    head=grid[0]
    if dated_session and head == ["","議案番号","件名","議決年月日","議決年月日","議決年月日","結果"]:
        # A single colspan heading covers three numeric cells. The session year
        # must agree with every date. Never attach the outcome to a title.
        for _,n,name,y,m,d,_ in grid[1:]:
            if not re.fullmatch(r"議案第[0-9]{1,4}号",n):
                continue
            if not all(re.fullmatch("[0-9]{1,4}",v) for v in (y,m,d)):
                raise ValueError("missing date")
            if date(int(y)+(2018 if len(y)<=2 else 0),int(m),int(d)).year!=year:
                raise ValueError("cross-year date")
            yield n,name
        return
    nums=[i for i,c in enumerate(head) if c in HEAD|{"議題番号","事件番号"}]
    names=[i for i,c in enumerate(head) if c in NAME|{"議案名等","案件","案件内容"}]
    if not names and dated_session and head == ["番号","件名等","議決月日","結果"]:
        # A broad "subject etc." header needs an explicit number and a dated vote column.
        for n,name,stamp,_ in grid[1:]:
            if not re.fullmatch(r"議案第[0-9]{1,4}号", n) or not stamp:
                continue
            if _calendar_year(stamp,year)!=year:
                raise ValueError("conflicting result date")
            if END.search(name) and not re.search("理由|概要|。",name):
                yield n,name
        return
    if not names and "議案番号" in head:
        names=[i for i,c in enumerate(head) if c in ("内容","議案")]
    if not nums and width in (2,3) and dated_session:
        # A headerless agenda needs explicit bill IDs and a conventional title suffix.
        for row in grid:
            if not re.fullmatch(r"議案第\d+号",row[0]) or not END.search(row[1]):
                continue
            if (tuple(row[:2]) in repeated or
                (width==3 and re.fullmatch(r"(?:原案)?(?:可決|否決|承認|認定|同意|撤回)",row[2]))):
                yield row[0], row[1]
        return
    if len(nums)!=1 or len(names)!=1:
        return
    no,subject=nums[0],names[0]
    dates=[i for i,h in enumerate(head) if DATE_COLUMN.fullmatch(h)]
    if any(explicit_year(head[i])-{year} for i in dates):
        raise ValueError("conflicting column year")
    all_numeric=all(re.fullmatch(r"\d{1,4}",r[no]) for r in grid[1:])
    for row in grid[1:]:
        if row[no]==head[no] and row[subject]==head[subject]:
            continue
        if len(set(row))==1 and SESSION.search(row[0]):
            if explicit_year(row[0])!={year}:
                raise ValueError("cross-year section")
            continue
        n=ATTACH.sub("",row[no])
        name=ATTACH.sub("",row[subject])
        if name!=row[subject]:
            name=name.removesuffix("本文の表示")
        if re.fullmatch(r"\d{1,4}",n):
            if no==1 and head[0] in ("","種別") and row[0]=="議案":
                # An embedded link may repeat the same title and bill ID.
                n="議案第"+n+"号"
                pair=name.split(n)
                if len(pair)!=2 or pair[0]!=pair[1].removeprefix("_"):
                    continue
                name=pair[0]
            elif head[no]=="議案番号" and dates and all_numeric:
                n="議案"+n
            else:
                continue
        elif not (NUMBER.fullmatch(n) or (head[no]=="議案番号" and re.fullmatch(r"第\d{1,4}号",n))):
            continue
        if head[subject] in ("内容","案件内容","議案") and not END.search(name):
            continue
        if not dated_session and not any(re.match(r"(令和\d+年|20\d\d年|R\d+[./])",row[i]) for i in dates):
            continue
        if any(_calendar_year(row[i],year)!=year for i in dates if row[i]):
            raise ValueError("cross-year row")
        yield n,name


def _minutes(text, year, council):
    if council+"議会" not in text[:100] or "会議録" not in text[:100]:
        return
    if explicit_year(text[:100])!={year} or "議事日程" not in text[:150]:
        return
    agenda,mark,debate=text.partition("本日の会議に付した事件")
    if not mark or len(agenda)>12000:
        return
    for m in re.finditer(r"○日程第\d+(議案第\d+号)([^○]{5,200})(?=○)",agenda):
        n,name=m.groups()
        if END.search(name) and n+name in debate:
            yield n,name


def _attachments(text, year):
    # A layout table may hold a complete list of named PDF links in one
    # cell. Require an explicit number on the left and file size on the right.
    if not re.search(r"提出議案|別冊議案|議案一覧",text[:600]):
        return
    if explicit_year(text).difference({year}):
        return
    for m in re.finditer(r"(?<!提出)(議案第[0-9]{1,4}号)_?([^■※]{5,180}?)"
                         r"\(PDF[:/]?[0-9.,]+(?:キロバイト|メガバイト|KB|MB)\)",text):
        n,name=m.groups()
        if END.search(name) and not re.search("報告第|認定第|同意第|承認第|議案第|PDF",name):
            yield n,name


def extract(page, ward):
    """Only the registered host, council and a single explicit calendar year qualify."""
    from daily import CODES
    if page.get("pdf") or page.get("office") or page.get("more") or not page.get("tables"):
        return
    url=urlsplit(page["url"])
    hosts={urlsplit(v).netloc for v in CODES.get(ward["code"],[ward.get("url","")])}
    if url.scheme!="https" or not url.netloc or url.netloc not in hosts or url.username is not None:
        return
    title=normalize(page.get("title",""))
    label=normalize(page.get("label",""))
    heads=[normalize(h) for h in page.get("heading",[])]
    sessions=[normalize(v) for v in page.get("table_sessions",[]) if v]
    captions=[normalize(v) for v in page.get("captions",[])]
    scope="|".join([title,label,*sessions,*captions])
    if not (SESSION.search(title) or CONTEXT.search(title)) or UNSAFE.search(scope) or BLOCK.search(scope):
        return
    if re.search("審査報告|委員会審査|委員長報告|提出予定|速報", "|".join(heads)):
        return
    council=normalize(ward["name"])
    meetings=[s for s in [title,*sessions,*captions,*heads] if SESSION.search(s)]
    for grid in page["tables"]:
        for row in grid:
            if len(row)>1 and len(set(row))==1 and SESSION.search(row[0]):
                meetings.append(row[0])
            if len(row)==1 and SESSION.search(title):
                # Use only a full meeting date, never the fiscal year or last update.
                meetings.extend(re.findall(r"会期(?:令和[0-9]{1,2}|20[0-9]{2})年[0-9]{1,2}月[0-9]{1,2}日",row[0][:200]))
    years=set().union(*(explicit_year(s) for s in [title,*meetings,*captions]))
    if not years and SESSION.search(title):
        years=explicit_year(label)
    if len(years)!=1 or explicit_year(label)-years or any(BLOCK.search(v) and explicit_year(v) for v in meetings):
        return
    year=years.pop()
    from collections import Counter
    duplicates=Counter(tuple(row[:2]) for g in page["tables"] for row in g if len(row) in (2,3))
    repeated={key for key,count in duplicates.items() if count>1}
    rows={}
    dated=any(explicit_year(s)=={year} for s in meetings)
    try:
        for grid in page["tables"]:
            if not grid:
                continue
            if grid[0]==["発言者","全発言者"] and len(grid)==2 and len(grid[1])==2 and grid[1][0]=="発言内容":
                pairs=_minutes(grid[1][1],year,council)
            elif len(grid)==1 and len(grid[0])==1 and dated:
                pairs=_attachments(grid[0][0],year)
            else:
                pairs=_table(grid,year,dated,repeated)
            for n,name in pairs:
                if not _title(name,year) or (n in rows and rows[n]!=name):
                    return
                rows[n]=name
    except ValueError:
        return
    if not rows or len(rows)>600 or council not in title+"".join(heads)+"".join(rows.values()):
        return
    return dict(year=year,url=page["url"],session=str(year)+"年議会資料",
                rows=[[n,t,""] for n,t in rows.items()])
