"""Follow official council navigation and collect five-year documents independently."""
import re
import json
from collections import Counter
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit
from integrity import parse_html, normalize, table_session
from documents_scan import expand_table
from recovery import alternatives, office

NAV = re.compile(r"(?:会議|本会議|定例会|議会|議案|審議|議決|採決|議事)(?:等)?の?(?:状況|内容|記録|経過|概要|報告|情報|結果|資料|開催|一覧|審議|議案|日程|案件)|会議録|議事録|定例会|臨時会|付議事件|提出議案|議案|議決|採決|議事日程|本会議|議会活動|議会広報|審議案件")
PAPER = re.compile("議会だより|議会広報|議会報|ぎかいだより|議会通信|議会たより|市会だより|広報議会|議会ダイジェスト")
NO = re.compile("募集|傍聴|名簿|視察|交際費|一般質問|選挙管理|審議会|教育委員会|議員紹介|議員報酬|中継|録画|予告|会議室|農業委員|請願|陳情|写真|意見交換|アンケート|政務活動費|委員会の|協議会|模擬|こども議会|子ども議会|議会事務局の|議員定数|会議規則")
HOSTS = ("dbsr.jp","kaigiroku.net","kaigiroku.jp","kensakusystem.jp","ssp.kaigiroku.net","gijiroku.com","giji.rocks")
YEAR = re.compile(r"(?:令和(\d{1,2})|(?:^|[^\d])(20\d{2}))年")
ISSUE = re.compile(r"第?\d{1,4}号|\d{1,2}月号")


def years(label):
    return {2018+int(a) if a else int(b) for a,b in YEAR.findall(label)}


def vendor(url):
    p=urlsplit(url)
    return p.scheme=="https" and not p.username and any(p.netloc.endswith("."+x) or p.netloc==x for x in HOSTS)


def rank(label, context, window):
    if not label or len(label)>165 or NO.search(label) or re.search("平成|昭和|令和元年",label):
        return None
    y=years(label)
    if y and not window.intersection(y):
        return None
    if re.fullmatch(r".{0,12}(?:市|町|村|区|県|府|道|都)?議会(?:トップ|ホームページ|事務局|のページ)?(?:\(外部リンク\))?",label):
        return 0
    if re.search("会議の状況|議決結果|審議結果|議案一覧|議案等|採決結果|議案審議|会議結果|提出議案|会議の結果",label):
        return 1
    if PAPER.search(label) or re.search('会議録検索|会議録の検索',label):
        return 4
    if NAV.search(label):
        return 2 if not re.search('議事録|会議録|議会の概要|議会の日程',label) else 5
    if context and re.fullmatch(r"(?:令和\d+|20\d\d)年度?(?:分|一覧|の会議|会議|の議会|の定例会|の議決結果)?",label):
        return 2
    if PAPER.search(context) and ISSUE.search(label):
        return 5
    if context and re.search("議決|議案|会議の状況|審議|採決",context) and re.search(r"第\d+回|\d+月|結果表|別紙",label):
        return 3
    return None


def explore_links(ward,seeds,read,allowed,now,end):
    window=set(range(end-4,end+1))
    queue={u:(-2,"入口","",0) for u in seeds}
    pages=[]; guides={}; seen=set(); stats=Counter(); failures=Counter()
    for s in ward["sources"]:
        if s["year"] in window:
            queue.setdefault(urldefrag(s["url"]).url,(3,s["title"],"",0))
    def priority(u):
        score,label,context,depth=queue[u]
        yy=max(years(label)&window,default=0)
        return score,stats[str(yy)],depth,-yy
    while queue and len(seen)<48:
        u=min(queue,key=priority)
        score,label,context,depth=queue.pop(u)
        if u in seen or not allowed(u):continue
        seen.add(u)
        stats[str(max(years(label)&window,default=0))]+=1
        try:
            data,base=read(u)
            page=dict(url=base,label=label,context=context)
            if data.startswith(b'%PDF'):
                from discovery_pdf import inspect_pdf
                page.update(inspect_pdf(data,label,context))
                pages.append(page)
                continue
            if data.startswith(b'PK\x03\x04'):
                page.update(office(data))
                pages.append(page)
                continue
            if not re.search(br"</html\s*>",data,re.I):raise ValueError("incomplete HTML")
            soup=parse_html(data)
            if not soup.title:raise ValueError("no title")
            title=normalize(soup.title.text)[:170]
            headings=[normalize(h.text)[:140] for h in soup.select("h1,h2")[:60]]
            page.update(title=title,heading=headings)
            ctx=title if NAV.search(title) or PAPER.search(title) else context
            if PAPER.search(label) and not PAPER.search(ctx):ctx=label
            if depth<6:
                links=list(alternatives(soup,base))
                for a in soup.select('a[href],option[value]'):
                    dest=a.get("href",a.get("value",""))
                    if not dest or dest.startswith(("#","javascript:")):continue
                    text=normalize(a.get_text(strip=True) or a.get('title','') or ''.join(i.get('alt','') for i in a.select("img")))
                    links.append((urldefrag(urljoin(base,dest)).url,text))
                for dest,t in links:
                    if len(dest)>1200 or dest in seen:continue
                    if not allowed(dest):
                        if vendor(dest) and re.search("会議録|議事録",t) and not NO.search(t):
                            guides.setdefault(dest,dict(url=dest,title="会議録検索（議会が案内する外部サイト）",parent=base))
                        continue
                    r=rank(t,ctx,window)
                    if r is None and depth<2 and re.search(r"/(?:shigikai|gikai|assembly|council)(?:/|\.)",urlsplit(dest).path,re.I) and not NO.search(t) and not years(t):
                        r=6
                    if r is None and depth==0 and ward.get("municipal") and re.fullmatch(
                            r"サイトマップ|(?:市|町|村|区|県|都|道|府)政(?:情報|案内)?|行政情報|行政・まちづくり|行政サイト|組織から探す|ホームページへ",t):
                        r=6
                    if r is None or (depth>1 and r==0):continue
                    if dest not in queue or queue[dest][0]>r:
                        queue[dest]=(r,t,ctx,depth+1)
            if not NO.search(title) and not NO.search(label):
                tables,sessions=council_tables(soup)
                page.update(more=any(normalize(a.text) in ("次へ","次のページ","次ページ") for a in soup.select("a[href]")),
                            captions=[normalize(t.text) for t in soup.select("caption")],
                            tables=tables,table_sessions=sessions)
                pages.append(page)
        except Exception as exc:
            error=str(exc)
            failures[error if error in ("host deferred","robots unavailable","robots excluded","redirect loop","HTTP 404","HTTP 410","unapproved redirect","incomplete HTML","size limit") else type(exc).__name__]+=1
    return dict(code=ward['code'],checked=now.date().isoformat(),attempts=len(seen),remaining=len(queue),
                errors=failures,pages=pages,external=list(guides.values()))


def bulletin(page, window):
    """Issue landing page with its own issue number, date and council context."""
    title=page.get("title","").split("|")[0]
    if page.get("pdf") or NO.search(title) or not ISSUE.search(title):
        return None
    if not PAPER.search(title+page.get("context","")):
        return None
    ys=years(title)
    if len(ys)!=1 or not ys<=window or len(title)>100:
        return None
    if not re.search(r"(?:令和\d+|20\d\d)年\d{1,2}月",title):return None
    return (next(iter(ys)),title if PAPER.search(title) else "議会だより "+title)


def apply_discovery(ward,result):
    from daily import HEAD,NAME,document,merge,CODES,add_records,NOW
    from integrity import split_sessions,validate
    import copy
    code=ward["code"]
    if code!=result["code"]:raise ValueError("wrong council")
    hosts={urlsplit(u).netloc for u in CODES[code]}
    def local(u):
        p=urlsplit(u)
        return p.scheme=="https" and p.netloc in hosts and not p.username
    fiscal=code in ("13107","13118")
    end=NOW.year-int(fiscal and NOW.month<4)
    window=set(range(end-4,end+1))
    updated=copy.deepcopy(ward)
    day=result['checked']
    seen=set()
    for p in result["pages"]:
        url=p['url']
        if not local(url) or url in seen:continue
        seen.add(url)
        title=p.get("title","")
        if NO.search(title) or NO.search(p["label"]) or p.get("more"):continue
        try:
            issue=bulletin(p,window) if not fiscal else None
            if issue:
                year,name=issue
                src=dict(year=year,url=url,title=name,topics="",checked=day)
                updated=add_records(copy.deepcopy(updated),[src])
            if not (p.get("pdf") or p.get("tables")):continue
            if p.get("pdf") and not re.search("議案|議決|採決|付議",normalize(p.get("text","")[:250])):continue
            if p.get("rawOrder"):
                from discovery_pdf import agreement
                p=agreement(p)
            if p.get("table_sessions") and len(p["tables"])==len(p["table_sessions"]):
                # Agendas often share a page with a calendar or separate petition tables.
                keep=[i for i,t in enumerate(p["tables"]) if t and not (
                      set(t[0]) & {"曜日","請願番号","陳情番号","発議番号"} and
                      not set(t[0]) & (HEAD|NAME) and not any("議案第" in row[0] for row in t if row))]
                if not keep:continue
                p=dict(p,tables=[p["tables"][i] for i in keep],
                       table_sessions=[p["table_sessions"][i] for i in keep])
            docs=[document(x,code,titles_only=True) for x in split_sessions(p)]
            if not docs or not all(docs) or any(d["year"] not in window for d in docs):continue
            if any(not d["rows"] or any(r[2] for r in d["rows"]) for d in docs):continue
            candidate=merge(copy.deepcopy(updated),docs,day)
            validate(candidate,fiscal)
            updated=candidate
        except (KeyError,TypeError,ValueError,IndexError):
            continue
    # Show verified official entry points separately from material and bill counts.
    links={x["url"]:x for x in updated.get("guides",[])}
    for p in result["pages"]:
        name=p.get("title","").split("|")[0]
        if p["url"] not in seen or p["url"]==ward["url"]:continue
        if re.fullmatch(r"(?:会議の状況|議決結果|会議結果|会議録検索|会議録の検索|議会だより|市議会だより|議会の会議録|定例会・臨時会)",name):
            links.setdefault(p["url"],dict(url=p["url"],title=name))
    for g in result["external"]:
        if local(g["parent"]) and vendor(g["url"]):
            links.setdefault(g["url"],g)
    if links:updated["guides"]=list(links.values())
    if updated!=ward:updated["checked"]=day
    validate(updated,fiscal)
    return updated


def council_tables(soup):
    """Project joint committee/plenary grids onto their explicit bill identity columns."""
    from daily import HEAD, NAME
    from integrity import MEETING
    out=[]; sessions=[]
    for t in soup.select("table"):
        if t.find("table") or not re.search("議案|件名|議事事件|議題|議決|採決",normalize(t.text)):continue
        header=next(iter(t.select("tr")),None)
        if not header:continue
        cells=[normalize(c.text) for c in header.select("th,td")]
        if any(v in ("議員名","会派名","氏名") for v in cells) and not NAME.intersection(cells):
            continue
        grid=expand_table(t)
        if not grid:continue
        if HEAD.intersection(grid[0]) and NAME.intersection(grid[0]) and any("本会議" in a for a in grid[0]):
            labels=[normalize(h.text) for h in t.find_all_previous(["h2","h3","h4","p"],limit=3)]
            if any(re.search(r"速報|審査報告|委員会審査結果|委員会審議結果|総件数|(?:全|合計)\d+件",x) for x in labels):
                raise ValueError("ambiguous result")
            meetings={m[0] for x in labels for m in MEETING.finditer(x)}
            if len(meetings)>1:raise ValueError("multiple sessions")
            session=next(iter(meetings),"")
            n,subject=([i for i,v in enumerate(grid[0]) if v in field] for field in (HEAD,NAME))
            if len(n)!=1 or len(subject)!=1:raise ValueError("ambiguous columns")
            pairs=[]
            for row in grid[1:]:
                if len(row)!=len(grid[0]):raise ValueError("truncated row")
                pair=[row[n[0]],row[subject[0]]]
                if not pairs or pairs[-1]!=pair:pairs.append(pair)
            grid=[["議案番号","件名"],*pairs]
        else:
            session=table_session(t)
        out.append(grid)
        sessions.append(session)
    return out,sessions
