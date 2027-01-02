"""Follow official council navigation and collect six-year documents independently."""
import re
import json
import time
import frontier
from collections import Counter
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit
from integrity import parse_html, normalize, table_session
from documents_scan import expand_table
from council_register import official_link, register, newsletter, integrate, ledger, plenary_minutes
from gap_html import NUMBER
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
    # Mixed indexes can lead to separate plenary pages. Keep NO on extraction.
    if label and "議案" in label and re.search("請願|陳情",label):
        label=re.sub("請願|陳情","",label)
    if not label or len(label)>165 or NO.search(label) or re.search("平成|昭和|令和元年",label):
        return None
    y=years(label)
    if y and not window.intersection(y):
        return None
    if re.search(r"提出議案件名|提出案件一覧|議決の内容|表決態度|議案等の議決|議案ごと|知事提出|議案と議決|採決の結果|審議の結果|定例県議会|定例議会|臨時議会",label):
        return -2
    if re.search(r"議案|採決|議決|審議結果|本会議|定例|臨時",context):
        if re.fullmatch(r"(?:令和\d+|20\d{2})年(?:度|分)?(?:\(.{1,20}\))?|(?:次へ|次のページ|次ページ|過去の一覧)|第\d+号(?:議案)?(?:\(PDF.*\))?",label):
            return 1
    if re.fullmatch(r"(?:提出(?:案件|議案)(?:等)?一覧|議案処理簿)(?:\(PDF.*\))?",label):
        return -3
    if re.fullmatch(r"(?:第\d+期\()?本会議\)?",label):
        return 0
    if re.fullmatch(r"(?:令和\d+年)?第\d+回(?:定例会|臨時会)",label):
        return 1
    if re.fullmatch(r".{0,12}(?:市|町|村|区|県|府|道|都)?議会(?:トップ|ホームページ|事務局|のページ)?(?:\(外部リンク\))?",label):
        return 0
    if re.search("会議の状況|議案の審議|議案処理|付議案件|議決の結果|議決結果|審議結果|議案一覧|議案等|採決結果|議案審議|会議結果|提出議案|会議の結果",label):
        return 1
    if PAPER.search(label) or re.search('会議録検索|会議録の検索',label):
        return 4
    if NAV.search(label):
        return 2 if not re.search('議事録|会議録|議会の概要|議会の日程',label) else 5
    if context and re.fullmatch(r"(?:令和\d+|20\d\d)年度?(?:分|一覧|の会議|会議|の議会|の定例会|の議決結果|の定例会・臨時会|開催分|会議結果|度の会議|分の会議結果)?",label):
        return 2
    if PAPER.search(context) and ISSUE.search(label):
        return 5
    if context and re.search("議決|議案|会議の状況|審議|採決",context) and re.search(r"第\d+回|\d+月|結果表|別紙",label):
        return 3
    return None


def archive_rank(label, context, window):
    """Navigation hints are never used to infer the year of a title."""
    if not label or len(label)>165 or NO.search(label) or re.search("平成|昭和|令和元年",label):
        return None
    ys=years(label)
    if ys and not window.intersection(ys):return None
    if re.search(r"議案の?賛否|議会で決まった|議決の?状況|付議事項|議事の?結果|審議の?状況|議員提出案件|定例[月会]|本会議録|議会会議録|議案書|提出議題|採決の?状況|議案等?の?処理|議会の?動き|審議案件|議会の?あゆみ|議案等?の?概要|議事案件|議会の?審議",label):
        return 2
    if re.search("市議会|町議会|村議会|県議会|議会事務局|議会のページ|議会ホームページ|議会サイト",label) and len(label)<38:
        return 3
    if not (NAV.search(context) or PAPER.search(context) or "議会" in context):
        return None
    if re.search("過去の|バックナンバー|以前の|年別|開催状況|審議案件|会議の結果|議事一覧|議決一覧|会議資料|定例月|議会資料|開催結果|日程表|付議案件|審議状況|議題一覧|議決事項|採決表",label):
        return 3
    if re.match(r"^(?:令和[0-9]+年|20[0-9]{2}年|R[0-9]{1,2}[.年/]|第[0-9]+回|[0-9]+月|[0-9]+年[0-9]+月|[0-9]+月会議)",label,re.I):
        return 3
    if re.fullmatch(r"(?:次へ|次のページ|次ページ|もっと見る|一覧を見る|過去の一覧|[0-9]{1,2})",label):
        return 6
    return None


def gateway(label, depth):
    """Administrative gateways before a council index, never external search links."""
    if depth>2 or NO.search(label) or len(label)>90:return False
    if re.fullmatch(r".{1,12}[市区町村都道府県]行政情報",label):return True
    if re.fullmatch(r"(?:サイトマップ|組織(?:一覧|から探す|で探す)|役場案内|市役所の組織|ホームページへ|行政情報|行政・まちづくり|行政サイト|総合メニュー.*|通常版(?:トップページ)?|公式ホームページへ)",label):
        return True
    if re.match(r"^(?:市|町|村|区|県|都|道|府)政(?:$|[・とや]|情報|案内|について|の情報|トップ)",label):return True
    return depth==0 and bool(re.match(r"^(?:くらし|暮らし|行政|住民の皆|市民の皆|町民の皆|村民の皆|町民の方|市民の方|村民の方|町の情報|市の情報|村の情報)",label))


def archive_links(code, allowed):
    path=Path(__file__).with_name("minutes_links.json")
    links=json.loads(path.read_text()).get(code,[])
    return [u for u in links if allowed(u)][:3]


def sitemap_entries(data,allowed):
    """Read literal council links only from same-origin, bounded sitemap documents."""
    from xml.etree import ElementTree
    if len(data)>5000000 or b"<!" in data or b"\x00" in data:return []
    root=ElementTree.fromstring(data)
    if root.tag.split("}")[-1]!="urlset":return []
    entries=[]
    for loc in root.iterfind("./{*}url/{*}loc"):
        url=(loc.text or "").strip()
        if not url or len(url)>1000 or not allowed(url):continue
        path=urlsplit(url).path.lower()
        if not re.search(r"/(?:[a-z]*gikai|assembly|council|gian|giketsu|teireikai)(?:[/_.-]|$)",path):continue
        if re.search("giin|meibo|iin[kc]ai|kousai|shisatsu|bouchou|ippan|senkyo",path):continue
        score=1 if re.search("gian|giketsu|saiketsu|kekka|teirei|shingi",path) else 5
        entries.append((score,url))
        if len(entries)>=500:break
    return entries


def complete_html(data):
    return bool(re.search(br"</html\s*>",data,re.I) or
                re.search(br"</body\s*>\s*(?:<!--\s*/?body\s*-->\s*)?$",data,re.I))


def pdf_target(data, base):
    """Read a literal same-site PDF reference without executing a redirect script."""
    if len(data)>2048 or b'viewbag-url' not in data:
        return
    fields=parse_html(data).select('input#viewbag-url[type="hidden"]')
    if len(fields)!=1:
        return
    path=fields[0].get("value","")
    if not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.pdf",path,re.I):
        return
    return urljoin(base,path)


def explore_links(ward,seeds,read,allowed,now,end,additional=None,previous=None,focus=None):
    window=set(range(end-5,end+1))
    from recovery import targets as scheduled_targets, coverage
    counts=coverage(ward,end)
    missing=scheduled_targets(ward,end,now.toordinal())
    if focus is None and previous is None and ward["code"].endswith("000") and additional is None and frontier.enabled():
        # Leave the current session to the normal status-aware pass.
        prior=sorted(y for y in missing if y<end)
        if prior:focus=prior[(now.toordinal()//4+int(ward["code"][:2]))%len(prior)]
    if focus is not None:missing={focus}
    deadline=time.monotonic()+(41 if previous is not None else 160)
    targets={}
    queue={} if additional is not None else {u:(-2,"入口","",0) for u in seeds}
    if additional is None and (previous is not None or ward.get("municipal")):
        for u in seeds[:1]:
            queue.setdefault(urljoin(u,"/sitemap.xml"),(-1,"sitemap","",0))
    if additional is None and missing and seeds:
        for u in archive_links(ward["code"],allowed):
            queue.setdefault(u,(1,"会議録","",0))
    pages=[]; guides={}; seen=set(); stats=Counter(); failures=Counter()
    for s in (additional if additional is not None else ward["sources"]):
        if s["year"] in window:
            addr=urldefrag(s["url"]).url
            if s["year"] in missing:
                targets[addr]=s["year"]
                queue.setdefault(addr,(1,s["title"],"",0))
    state=frontier.Frontier(ward["code"] if additional is None else "",allowed,now.toordinal(),queue)
    def priority(u):
        score,label,context,depth=queue[u]
        yy=targets.get(u) or max(years(label)&window,default=0)
        if not yy:
            candidates=years(context)&window
            if len(candidates)==1:yy=next(iter(candidates))
        if focus and yy==focus:score-=5
        if label=="入口":score=-9
        elif frontier.digest(u) in state.recent:score+=12
        if re.search("情報セキュリティ|例規集|政務活動費|議会のしくみ|議会の仕組み|だより|日程表|一般質問|議員名簿|議会の概要",label):score+=6
        if re.search("議決結果|審議結果|知事提出|提出議案|採決結果|議案一覧|議案等の議決|議案件名|表決結果|議決の内容",label):score-=3
        if yy and yy not in missing:score+=6
        elif counts.get(yy):score+=1  # empty years first at equal rank
        if previous and u in previous and depth and score>=0:score+=3
        if yy in missing and re.search("議案|本会議|会議録|議事日程|採決|議決|定例|臨時",label+context):
            score-=2
        # Rotate ties to keep long archive indexes from starving older documents.
        return score,stats[str(yy)],depth,-yy
    while queue and len(seen)<(18 if additional is not None else 48) and time.monotonic()<deadline:
        candidates=list(queue)
        offset=((now.toordinal()//4)*13+int(ward["code"]))%len(candidates)
        u=min(candidates[offset:]+candidates[:offset],key=priority)
        score,label,context,depth=queue.pop(u)
        if u in seen or not allowed(u):continue
        if previous and u in previous and re.search(r"\.(?:pdf|xlsx|docx)$",urlsplit(u).path,re.I):continue
        seen.add(u)
        stats[str(targets.get(u) or max(years(label)&window,default=0))]+=1
        try:
            data,base=read(u)
            if label=="sitemap":
                for priority_level,dest in sitemap_entries(data,allowed):
                    if dest not in seen:queue.setdefault(dest,(priority_level,"公式サイトマップ","",1))
                continue
            if depth<8 and (pdf:=pdf_target(data,base)) and allowed(pdf):
                if pdf not in seen:queue.setdefault(pdf,(score,label,context,depth+1))
                continue
            page=dict(url=base,label=label,context=context)
            import hashlib
            page["digest"]=hashlib.sha256(data).hexdigest()
            if data.startswith(b'%PDF'):
                from discovery_pdf import inspect_pdf
                page.update(inspect_pdf(data,label,context))
                pages.append(page)
                continue
            if data.startswith(b'PK\x03\x04'):
                page.update(office(data))
                pages.append(page)
                continue
            # HTML5 permits the closing html tag to be omitted. Still require
            # an explicit end of body and no trailing content except comments.
            complete=complete_html(data)
            if not complete and not re.search(br"</(?:main|article)>",data,re.I):
                raise ValueError("incomplete HTML")
            soup=parse_html(data)
            if not soup.title:raise ValueError("no title")
            title=normalize(soup.title.text)[:170]
            if re.search("メンテナンス中|一時休止中|サービス停止中|ただいま工事中",title):
                raise ValueError("maintenance")
            headings=[normalize(h.text)[:140] for h in soup.select("h1,h2")[:60]]
            page.update(title=title,heading=headings)
            if re.search("議案|議決|審議結果|定例|臨時|採決|議事日程",title+label):
                items=[]
                for tag in soup.select("li,p,dt,dd,a,h3,h4,div"):
                    if tag.name=="div" and tag.find(True,recursive=False):continue
                    item=normalize(tag.get_text(" ",strip=True))
                    if 10<=len(item)<=240 and (NUMBER.match(item) or re.match(r"^(?:日程第?\d+[:、.]?)?(?:議員提出議案|議案|市長提出議案|町長提出議案|村長提出議案|発議|議員提出第|第)(?:第)?\d+号",item)):
                        items.append(item)
                if 0<len(items)<=1000:page["itemLines"]=list(dict.fromkeys(items))
            ctx=title if NAV.search(title) or PAPER.search(title) else context
            if PAPER.search(label) and not PAPER.search(ctx):ctx=label
            if depth<(8 if ward.get("municipal") else 6):
                links=list(alternatives(soup,base))
                for a in soup.select('a[href],area[href],option[value]'):
                    dest=a.get("href",a.get("value",""))
                    if not dest or dest.startswith(("#","javascript:")):continue
                    text=normalize(a.get_text(strip=True) or a.get('title','') or a.get('alt','') or ''.join(i.get('alt','') for i in a.select("img")))
                    if (not text or re.fullmatch(r"(?:PDF|資料|詳細|こちら)(?:\(.*\))?",text,re.I)) and urlsplit(dest).path.lower().endswith(".pdf"):
                        tr=a.find_parent("tr")
                        hint=normalize(tr.get_text()) if tr else ""
                        meeting=re.findall(r"第\d+回(?:定例会|臨時会)",hint)
                        if len(meeting)==1 and len(tr.select("a[href]"))==1 and not NO.search(hint):
                            dates=years(hint)
                            if len(dates)==1:text=str(next(iter(dates)))+"年"+meeting[0]+"会議録"
                    links.append((urldefrag(urljoin(base,dest)).url,text))
                for dest,t in links:
                    if dest.startswith("http:"):
                        dest=official_link(base,dest,allowed)
                    if not dest or len(dest)>1200 or dest in seen:continue
                    if not allowed(dest):
                        if vendor(dest) and re.search("会議録|議事録",t) and not NO.search(t):
                            guides.setdefault(dest,dict(url=dest,title="会議録検索（議会が案内する外部サイト）",parent=base))
                        continue
                    r=rank(t,ctx,window)
                    if r is None:r=archive_rank(t,ctx or label,window)
                    if r is None and ctx and NAV.search(ctx) and re.fullmatch(r"(?:会議|議会|定例会|臨時会|審議|採決|議決|議案)?(?:の)?(?:結果|提案内容|資料一覧|議事日程|結果一覧|議決一覧|会議資料|提出案件)(?:\(PDF.*\))?",t):
                        r=2
                    if r is None and depth<2 and re.search(r"/(?:shigikai|gikai|assembly|council)(?:/|\.)",urlsplit(dest).path,re.I) and not NO.search(t) and not years(t):
                        r=6
                    if r is None and (ward.get("municipal") or not ward["sources"]) and gateway(t,depth):
                        r=6
                    if r is None or (depth>1 and r==0 and not ward.get("municipal")):continue
                    if dest not in queue or queue[dest][0]>r:
                        queue[dest]=(r,t,ctx,depth+1)
            if not complete:raise ValueError("incomplete HTML")
            if not NO.search(title) and not NO.search(label):
                tables,sessions=council_tables(soup)
                page.update(more=any(normalize(a.text) in ("次へ","次のページ","次ページ") for a in soup.select("a[href]")),
                            captions=[normalize(t.text) for t in soup.select("caption")],
                            tables=tables,table_sessions=sessions)
                pages.append(page)
        except Exception as exc:
            error=str(exc)
            failures[error if re.fullmatch(r"robots unavailable HTTP [0-9]{3}",error) or error in ("maintenance","host deferred","robots unavailable","robots excluded","redirect loop","HTTP 404","HTTP 410","unapproved redirect","incomplete HTML","size limit") else type(exc).__name__]+=1
    state.save(queue,pages,priority)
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
    window=set(range(end-5,end+1))
    from archive_titles import valid_name, duplicate_alias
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
            if issue and not result.get("archived"):
                year,name=issue
                src=dict(year=year,url=url,title=name,topics="",checked=day)
                updated=add_records(copy.deepcopy(updated),[src])
            if not (p.get("pdf") or p.get("tables")):continue
            if p.get("pdf") and not re.search("議案|議決|採決|付議|議事日程|本日の会議に付した事件",normalize(p.get("text","")[:9000])):continue
            original=p
            if p.get("pdf") and not fiscal:
                doc=ledger(p,ward) or plenary_minutes(p,ward) or register(p,ward) or newsletter(p,ward)
                if doc and doc["year"] in window:
                    updated=integrate(updated,doc,day)
                    continue
            if p.get("rawOrder"):
                from discovery_pdf import agreement, grid_agreement, ordered_table
                for parse in (grid_agreement,ordered_table,agreement):
                    p=parse(p)
                    if not p.get("pdf"):break
            if p.get("table_sessions") and len(p["tables"])==len(p["table_sessions"]):
                # Agendas often share a page with a calendar or separate petition tables.
                keep=[i for i,t in enumerate(p["tables"]) if t and not (
                      set(t[0]) & {"曜日","請願番号","陳情番号","発議番号"} and
                      not set(t[0]) & (HEAD|NAME) and not any("議案第" in row[0] for row in t if row))]
                if not keep:continue
                p=dict(p,tables=[p["tables"][i] for i in keep],
                       table_sessions=[p["table_sessions"][i] for i in keep])
            try:
                docs=[document(x,code,titles_only=True) for x in split_sessions(p)]
            except ValueError:
                docs=[]
            if not fiscal and (not docs or not all(docs)):
                from archive_titles import dated_table, filing, numbered_lines, minutes
                from agenda_evidence import evidence, recorded_tables
                fallback=(filing(original) or numbered_lines(original) or minutes(original) or evidence(original)) if original.get("pdf") else (dated_table(original) or recorded_tables(original))
                docs=[fallback] if fallback else []
            if not docs or not all(docs) or any(d["year"] not in window for d in docs):continue
            if any(not d["rows"] or any(r[2] or not valid_name(r[1]) for r in d["rows"]) for d in docs):continue
            if duplicate_alias(updated,docs):continue
            candidate=merge(copy.deepcopy(updated),docs,day)
            validate(candidate,fiscal)
            updated=candidate
        except (KeyError,TypeError,ValueError,IndexError):
            continue
    from gap_recovery import recover
    updated=recover(updated,result,end)
    if not fiscal:
        from annual_register import supplement
        updated=supplement(updated,result["pages"],hosts,window,day)
    if result.get("archived"):
        if updated!=ward:updated["checked"]=day
        return updated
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
