"""Index only dated, uniquely numbered plenary rows. Never infer a vote."""
from collections import defaultdict
from copy import deepcopy
from datetime import date
import re
from urllib.parse import urlsplit
from integrity import normalize,validate
from archive_titles import valid_name,explicit_year
from gap_html import NUMBER,ATTACH

SESSION=re.compile(r"(?:令和(\d{1,2})年|(20\d{2})年)(?:第\d+回|\d+月(?:第\d+回)?)(?:前期|後期)?(?:[一-龥ぁ-んァ-ン]{1,14}議会)?(?:定例(?:会|議会|県議会)|臨時(?:会|議会|県議会)|通常会議)")
NO=re.compile("委員会審査|審査報告|議会だより|審議会|協議会|訂正前|未定稿|模擬|一般質問|議事録|会議録|予定|募集|速報")
NUM={"議案番号","番号","案番号","議案等番号","議案の番号","議案No.","議案第","議番号"}
NAME={"件名","議案名","題名","議案件名","議案の件名","議案の名称","議案名等","議案等の件名","議案等件名"}
BLOCK=re.compile(r"請願|陳情|意見書|議員派遣|議員の派遣|継続審査|撤回済|採択|趣旨採択|賛否一覧|議決結果|採決結果|議案番号|委員長報告|[○×●]|[。、・:]$|^第\d+号$")
DATE=re.compile(r"(?:令和|R)?(\d{1,4})[年.](\d{1,2})[月.](\d{1,2})日?")
def dated(stamp,year):
    m=DATE.fullmatch(stamp)
    if not m:return False
    y=int(m[1])
    try:return date(y+2018 if y<100 else y,int(m[2]),int(m[3])).year==year
    except ValueError:return False

def rows(page,ward):
    pdf=page.get("pdf")
    if page.get("more") or not page.get("url","").startswith("https://"):return
    label=normalize(page.get("label",""))
    if pdf:
        if page.get("method")!="text":return
        layout,raw=[page.get(k,"") for k in ("text","rawOrder")]
        if not raw or any(v.count("\f")!=page.get("pageCount") or "�" in v for v in (raw,layout)):return
        layout,raw=normalize(layout),normalize(raw)
        title=layout[:240].split("議案番号")[0]
        if ward["name"] not in layout or not re.search("提出議案|議決結果|採決結果|議案一覧|審議結果",layout[:240]):return
        grids=page.get("grids",[])
    else:
        title=normalize(page.get("title",""))
        title+="".join(page.get("heading",[])[-1:]) if "議案" not in title and not SESSION.search("".join(page.get("heading",[])[-1:])) else ""
        if ward["name"] not in title or not re.search("議案|議決結果|採決結果|審議結果",title):return
        grids=page.get("tables",[])
        if not SESSION.search(title) and len(grids)==1 and len(grids[0])>=3:
            header,merged=grids[0][:2]
            if (header==["議案番号","件名"] and len(merged)==2 and merged[0]==merged[1]
                    and SESSION.match(merged[0]) and all(len(r)==2 and r[0]!=r[1] for r in grids[0][2:])):
                title+=merged[0]
    if NO.search(title+label):return
    sessions=list(SESSION.finditer(title))
    if len(sessions)!=1:return
    session=sessions[0]
    year=int(session[2]) if session[2] else int(session[1])+2018
    if explicit_year(label)-{year}:return
    if pdf and (session[0] not in raw or any(int(m[2] or 2018+int(m[1]))!=year for m in SESSION.finditer(layout))):return
    seen=defaultdict(set)
    for i,t in enumerate(grids):
        if not t or len(t)>500:continue
        if t[0]==["議案番号件名議決年月日議決の結果"] and not pdf:
            t=[["議案番号","件名","議決年月日","議決の結果"],*t[1:]]
        if pdf and t[0][:3]==["議案等番号","","件名"]:
            # Never carry a category across a page or include continued business.
            group=""
            for r in t[1:]:
                if len(r)!=len(t[0]):group="";continue
                if r[0]:group=r[0]
                n,tit=r[1:3]
                if (group=="議案" and re.fullmatch(r"第\d+号",n)
                        and valid_name(tit) and not BLOCK.search(tit) and not NO.search(tit)
                        and n in raw and tit in raw and n+tit in layout):
                    seen["議案"+n].add(tit)
            continue
        caps=page.get("captions",[])
        if len(caps)==len(grids) and re.search("継続|請願|陳情|意見書|派遣",caps[i]):continue
        if any(re.search("請願番号|陳情番号|意見書番号",c) for c in t[0]):continue
        for j,h in enumerate(t[:3]):
            ids=[i for i,v in enumerate(h) if v in NUM]
            names=[i for i,v in enumerate(h) if v in NAME]
            if len(ids)==len(names)==1:break
        else:continue
        dates=[i for i,v in enumerate(h) if v in ("議決年月日","提出年月日","採決年月日")]
        for row in t[j+1:]:
            if len(row)!=len(h):continue
            n,tit=row[ids[0]],ATTACH.sub("",row[names[0]])
            if not valid_name(tit) or BLOCK.search(tit) or NO.search(tit):continue
            if not (NUMBER.fullmatch(n) or re.fullmatch(r"(?:第\d{1,4}号|(?:議員提出|[定臨]県)第\d{1,4}号議案)",n)):
                if not (re.fullmatch(r"[1-9]\d{0,3}",n) and (h[ids[0]]=="議案番号" or (h[ids[0]]=="番号" and h[names[0]]=="議案名")) and
                        ((dates and all(dated(row[col],year) for col in dates)) or
                         (not pdf and len(caps)==len(grids) and "知事提出議案" in caps[i])) and
                        re.search("条例|予算|契約|の件$|について$|の指定$|の変更$",tit)):continue
            if any(row[col] and not dated(row[col],year) for col in dates):continue
            if pdf and "議決番号" in h and (not dates or any(not dated(row[col],year) for col in dates)):continue
            if pdf and not (tit in raw and n in raw and tit[:8] in layout and n in layout and
                            (n+tit in raw or n+tit in layout)):continue
            seen[n].add(tit)
    if not pdf:
        for line in page.get("itemLines",[]):
            m=NUMBER.match(line)
            if not m:continue
            name=ATTACH.sub("",line[m.end():].lstrip("・:：_"))
            if valid_name(name) and not BLOCK.search(name) and not NO.search(name) and re.search(r"(?:条例案|の件|について|予算案)$",name):
                seen[m[0]].add(name)
    if seen:
        return dict(url=page["url"],year=year,session=session[0],
                    rows=[[k,next(iter(v)),""] for k,v in seen.items() if len(v)==1])

def append(ward,doc,day):
    from daily import merge,norm
    from archive_titles import duplicate_alias
    refs={s["url"]:s for s in ward["sources"]}
    existing=ward["bills"]+ward.get("titleIndex",[])
    def identity(n):
        return tuple(re.findall(r"\d+",normalize(n)))
    selected=[]
    for n,t,status in doc["rows"]:
        if status:raise ValueError("title only")
        ambiguous=False
        for old in existing:
            ref=refs[old["source"]]
            if ref["year"]!=doc["year"]:continue
            same=identity(old["number"])==identity(n)
            if (same or not old["number"]) and norm(old["name"]).removesuffix("案")==norm(t).removesuffix("案"):
                ambiguous=True;break
            if same and (old["source"]==doc["url"] or doc["session"] in normalize(ref["title"])):
                ambiguous=True;break
        if not ambiguous:selected.append([n,t,""])
    if not selected:return ward
    doc=dict(doc,rows=selected)
    if duplicate_alias(ward,[doc]):return ward
    candidate=merge(deepcopy(ward),[doc],day)
    validate(candidate)
    return candidate


def contents(page,ward):
    """A title in the contents must match its numbered original on a later page."""
    if not page.get("pdf") or page.get("method")!="text" or page.get("more"):return
    pages=page["text"].split("\f")
    if len(pages)!=page.get("pageCount",0)+1 or len(pages)<3:return
    cover=normalize(pages[0])
    if ward["name"]+"議会" not in cover or NO.search(cover):return
    stamp=re.match(r"令和(\d+)年(\d+)月(\d+)日",cover)
    session=re.search(r"第\d+回(?:定例会|臨時会|通常会議)議案",cover)
    if not stamp or not session:return
    year=2018+int(stamp[1])
    if not dated(stamp[0],year):return
    items={}
    for i,text in enumerate(pages[:6]):
        if "目次" not in normalize(text[:200]) or session[0] not in normalize(text[:200]):continue
        for line in text.splitlines():
            m=re.fullmatch(r"(第\d+号議案|議案第\d+号)(.{5,200}?)(?:[.・…]{3,})(\d+)",normalize(line))
            if not m:continue
            n,name,num=m.groups()
            if not valid_name(name) or BLOCK.search(name) or not i+1<int(num)<len(pages):continue
            if not normalize(pages[int(num)-1]).startswith(n+name):continue
            if n in items and items[n]!=name:return
            items[n]=name
    if items:return dict(url=page["url"],year=year,session=stamp[0]+session[0][:-2],
                         rows=[[k,v,""] for k,v in items.items()])


def supplement(ward,pages,hosts,window,day):
    updated=ward
    for page in pages:
        try:
            u=urlsplit(page["url"])
            if (u.scheme!="https" or u.username is not None or u.netloc not in hosts
                    or re.search(r"(?i)[?&](?:auth|session|token|key|password)=",page["url"])):continue
            doc=rows(page,ward) or contents(page,ward)
            if doc and doc["year"] in window:
                updated=append(updated,doc,day)
        except (IndexError,ValueError,KeyError,TypeError):
            continue
    return updated
