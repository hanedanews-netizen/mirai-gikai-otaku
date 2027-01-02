"""Collect public records for review. Never execute content from a council."""
import concurrent.futures, hashlib, json, re, sys, time, unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urldefrag, urlencode
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

import os
import threading
from collections import defaultdict
import requests
AUTO = os.getenv("GIKAI_DAILY") == "1"
from pdf_review import extract
from documents_scan import read_pdf, expand_table
import recovery
from integrity import parse_html, table_session

ROOT = Path(__file__).resolve().parent
SEEDS = json.loads((ROOT/"councils.json").read_text())
NOW = datetime.now(ZoneInfo("Asia/Tokyo"))
UA = "HanedaNews-CouncilIndex/1.0 (+https://hanedanews.com/)"
PENDING = re.compile("提出予定|付議予定|上程予定|審議中|審査中|継続審査|審査継続")
RELATED = re.compile(r"提出議案|審議案件|議案等|議案一覧|議案の内容|議決|採決表|審議結果|会議結果|定例会|臨時会|定例議会|議案の概要|議案賛否|会議の結果|議案書|付議案件|提出案件|議会だより|議会報|会議録|議事録|議案件名|議案の審議|会議の概要|議会の日程と結果|議会の結果|会議の記録|採決結果|付議事件|議案審議|議会情報|市会だより|議案書|議案結果|本会議の結果|審査結果一覧|議会の動き|議会臨時会|議会定例会|定\([0-9]+号")
EXCLUDE = re.compile("中継|録画|陳情|請願|一般質問|傍聴|委員会日程|会議日程|会議予定|通告|カレンダー|動画")
STATE = re.compile("可決|否決|撤回|廃案|取下|審議中|審査中|継続審査|審査継続|提出予定|付議予定|上程予定")

def clean(t):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", t))

def recent(label):
    match = re.search(r"令和(\d+)年|(20\d\d)年",label)
    if not match:
        return not re.search("平成|昭和|令和元",label)
    y = int(match[1])+2018 if match[1] else int(match[2])
    return NOW.year-1 <= y <= NOW.year+1

LOCKS=defaultdict(threading.Lock)
LAST={}

def collect(code, archive_only=False, explore=False, snapshot=None, alternatives=None, previous=None, focus=None):
    urls = SEEDS[code]
    hosts = {urlsplit(x).netloc for x in urls}
    session = requests.Session()
    session.headers.update({"User-Agent": UA})
    robots, seen, errors, pages = {}, set(), [], []
    queue = [(0,x,"入口") for x in urls]
    archive=snapshot or json.loads((ROOT/code/"ward.json").read_text())
    queue.extend((0,urldefrag(s["url"]).url,s["title"]) for s in archive["sources"][:2] if not AUTO or recent(clean(s["title"])))
    if AUTO:
        queue.extend((0,b["source"],"未決") for b in archive["bills"] if b["status"] in ("preparing","introduced"))
    end = NOW.year - int(code in ("13107","13118") and NOW.month < 4)
    missing = recovery.targets(archive, end, NOW.toordinal()) if AUTO else set()
    extra = {}
    stale = {}
    replacements = {}
    supplements = []
    stats = defaultdict(int)
    if archive_only:
        queue = []
    def allowed(url):
        p=urlsplit(url)
        return p.scheme=="https" and p.netloc in hosts and not p.username
    def read(url, redirects=0, chain=()):
        if url in chain:raise ValueError("redirect loop")
        host=urlsplit(url).netloc
        with LOCKS[host]:
            response=download(url,host)
        if isinstance(response,str):
            if redirects>=3 or not allowed(response):raise ValueError("unapproved redirect")
            return read(response,redirects+1,chain+(url,))
        return response,url
    def download(url,host):
        for attempt in range(2):
            try:
                return fetch(url,host,attempt)
            except TemporaryFailure:
                stats["retry503"]+=1
                time.sleep(15)

    class TemporaryFailure(Exception):
        pass

    def fetch(url,host,attempt):
        if host not in robots:
            robots[host]=None
            r=session.get("https://"+host+"/robots.txt",timeout=12,allow_redirects=False)
            # Follow only local HTTPS robots redirects and use the actual final status.
            for _ in range(3):
                if r.status_code not in (301,302,303,307,308) or not r.is_redirect:break
                dest=urljoin(r.url,r.headers["Location"])
                if not allowed(dest) or urlsplit(dest).netloc!=host:break
                time.sleep(1)
                r=session.get(dest,timeout=12,allow_redirects=False)
            if r.status_code==503 and not attempt and "Retry-After" not in r.headers:
                del robots[host]
                raise TemporaryFailure()
            bot=RobotFileParser()
            if r.status_code==200 and re.search(r"<(?:!doctype|html|head)\b",r.text[:512],re.I):
                raise ValueError("robots unavailable")
            if r.status_code not in (200,404,410):
                raise ValueError("robots unavailable HTTP "+str(r.status_code))
            bot.parse(r.text.splitlines() if r.ok else [])
            robots[host]=bot
        bot=robots[host]
        if not bot:raise ValueError("robots unavailable")
        if not bot.can_fetch(UA,url):
            raise ValueError("robots excluded")
        rate=bot.request_rate(UA)
        delay=max(1,bot.crawl_delay(UA) or bot.crawl_delay("*") or 0,
                  rate.seconds/rate.requests if rate and rate.requests else 0)
        if delay>60:raise ValueError("long crawl delay: defer")
        time.sleep(max(0,delay-(time.monotonic()-LAST.get(host,time.monotonic()))))
        LAST[host]=time.monotonic()
        with session.get(url,timeout=17,stream=True,allow_redirects=False) as r:
            if r.status_code==503 and not attempt and "Retry-After" not in r.headers:
                raise TemporaryFailure()
            if r.status_code in (403,429,503) or "Retry-After" in r.headers:
                robots[host]=None
                raise ValueError("host deferred")
            if AUTO and r.is_redirect:
                return urldefrag(urljoin(url,r.headers["Location"]))[0]
            if AUTO and r.status_code != 200:raise ValueError("HTTP "+str(r.status_code))
            if r.is_redirect:
                raise ValueError("redirect")
            r.raise_for_status()
            data=bytearray()
            for chunk in r.iter_content(65536):
                data.extend(chunk)
                if len(data)>12582912:
                    raise ValueError("size limit")
            return bytes(data)
    # Keep active business on the status-aware path. Other incomplete archives
    # get a discovery pass on a rotating quarter of the daily schedule.
    pending=any(b["status"] in ("introduced","preparing") for b in archive["bills"])
    if explore or (AUTO and not archive_only and missing and not pending
                   and (not any(recovery.coverage(archive,end).values()) or recovery.rotation(code,NOW.toordinal())%4==0)):
        from discovery import explore_links
        result=explore_links(archive,urls,read,allowed,NOW,end,alternatives,previous,focus)
        result["discovery"]=True
        return result
    while queue and len(seen)<(48 if AUTO else 18):
        queue.sort(key=lambda row:row[0])
        priority,url,label=queue.pop(0)
        if url in seen or not allowed(url):continue
        seen.add(url)
        try:
            body,base=read(url)
            item=dict(url=url,label=label,digest=hashlib.sha256(body).hexdigest())
            if AUTO and body.startswith(b"PK\x03\x04"):
                item.update(recovery.office(body))
                pages.append(item)
                continue
            if body.startswith(b"%PDF"):
                item["pdf"]=True
                previous=ROOT/"fingerprints.json"
                known=json.loads(previous.read_text()) if previous.exists() else {}
                fingerprint=hashlib.sha256(json.dumps({"url":url,"pdf":True,"digest":item["digest"]},sort_keys=True).encode()).hexdigest()
                if AUTO:
                    item.update(read_pdf(body,label))
                elif known.get(hashlib.sha256(url.encode()).hexdigest())!=fingerprint:
                    item["method"], item["text"]=extract(body, scan=not AUTO)
                    if not item["text"].strip():
                        raise ValueError("PDF text unavailable")
                pages.append(item)
                continue
            if AUTO and not re.search(br"</html\s*>", body, re.I):
                raise ValueError("incomplete HTML")
            soup=parse_html(body)
            if AUTO:
                for dest,text in recovery.alternatives(soup,base):
                    if allowed(dest):
                        extra[dest]=text
            if AUTO:
                tables=[table for table in soup.select("table") if not table.find("table") and re.search("議案|議決|採決|議事事件|議題|件名|審議結果",clean(table.get_text()))]
                item["tables"]=[expand_table(t) for t in tables]
                item["table_sessions"]=[table_session(t) for t in tables]
                item["captions"]=[clean(t.get_text())[:140] for t in soup.select("caption")]
                item["heading"]=[clean(h.get_text())[:150] for h in soup.select("h1,h2")[:10]]
                item["merged"]=any(t.select_one("[rowspan],[colspan]") for t in soup.select("table") if "議案" in t.get_text())
                item["more"] = any(clean(a.text) in ("次へ","次のページ","次ページ") for a in soup.select("a[href]"))
            if code=="13402" and url.endswith("/php/press.php"):
                item.update(title="広報あおがしま", links={}, rows=[], notices=[])
                for a in soup.select('a[href]'):
                    if re.fullmatch(r"koho[0-9]{4}\.pdf",a["href"]):
                        dest=urljoin(url,"/press/"+a["href"])
                        item["links"][dest]=clean(a.text)
                        queue.append((2,dest,clean(a.text)))
                if not item["links"]:raise ValueError("missing bulletin links")
                pages.append(item)
                continue
            if not soup.title:raise ValueError("no title")
            title=clean(soup.title.get_text())[:160]
            item.update(title=title,links={},rows=[],notices=[])
            pages.append(item)
            if not recent(title):continue
            for a in soup.select("a[href]"):
                dest=urldefrag(urljoin(base,a["href"]))[0]
                t=clean(a.get_text(strip=True) or "".join(i.get("alt","") for i in a.select("img")))
                if not t or len(t)>155 or not allowed(dest) or not recent(t) or EXCLUDE.search(t):continue
                if AUTO and a.find_parent(["header","footer","nav","aside"]) and priority>0:
                    continue
                if AUTO and (re.search("だより|会議録|議事録|議会報|議会の動き|中継",t)
                             or re.search(r"令和"+str(NOW.year-2019)+"年",t) and NOW.month>3):continue
                if archive.get("municipal") and t in {"議会","市議会","町議会","村議会",archive["name"]+"議会","議会事務局"}:
                    rank=1
                elif PENDING.search(t) or 'yoteianken' in dest:
                    rank=1
                elif re.fullmatch(r"令和\d+年度?",t) and str(NOW.year-2018) in t:
                    rank=2
                elif "委員会審査案件" in t:
                    continue
                elif AUTO and re.search("議決の結果|議決状況|議案等の結果|議案審査|議案及び|本会議結果|議事事件|議案の賛否|議案名|審議の結果|提出された議案|議案・議決",t):
                    rank=2
                elif RELATED.search(t):
                    rank=3 if re.search("提出議案|議案の内容|議案一覧|議決結果|審議結果|議案賛否",t) else 4
                else:continue
                item["links"][dest]=t
                if re.search("令和"+str(NOW.year-2019)+"年",t):rank+=5
                if re.search("令和"+str(NOW.year-2018)+"年",t) and "会議結果" in t:rank=2
                queue.append((rank,dest,t))
            if code=="13209":
                for option in soup.select("option[value]"):
                    value=option["value"]
                    if re.fullmatch(r"20[0-9]{2}/[0-9]{2}/[0-9]{2},20[0-9]{2}/[0-9]{2}/[0-9]{2},[0-9]+",value) and recent(clean(option.text)):
                        dest=urljoin(url,"/g07_giketsu.asp?Sflg=2&KAIGI="+value)
                        item["links"][dest]=clean(option.text)
                        queue.append((2,dest,clean(option.text)))
            if code in ("13103","13121"):
                for opt in soup.select('select[name=kaigi] option[value]')[1:4]:
                    val=opt.get("value","")
                    if re.fullmatch(r"[0-9/,]+",val):
                        dest=url.split("?")[0]+"?Sflg=2&smode=3&"+urlencode({"kaigi":val},safe="")
                        queue.append((2,dest,clean(opt.text)))
            for tr in soup.select("tr"):
                row=[clean(c.get_text(" ",strip=True))[:350] for c in tr.find_all(["th","td"],recursive=False)]
                if row and (re.match("令和[0-9]+年第",row[0]) or STATE.search("".join(row)) or PENDING.search(title) or re.search("第[0-9]+号","".join(row)[:32])):
                    item["rows"].append(row)
            for tag in soup.select("h2,h3,h4,p,li,dd"):
                text=clean(tag.get_text(strip=True))
                if 3<len(text)<190 and (PENDING.search(text) or PENDING.search(title) or (not code.startswith("131") and STATE.search(text)) or (code=="13102" and tag.name=="h4")):
                    item["notices"].append(text)
        except Exception as e:
            if AUTO and str(e) in ("HTTP 404","HTTP 410"):
                stale[url] = label
            pages[:] = [p for p in pages if p["url"] != url]
            errors.append([url,str(e)[:150]])
    # Only repair an obsolete optional source when an official parent now links
    # the exact same, fully identified meeting under one new address.
    if AUTO:
        for old, label in stale.items():
            if old in urls or label in ("入口","未決"):
                continue
            matches = [u for u,t in extra.items() if t==clean(label) and u!=old]
            if len(matches)!=1:
                continue
            new = matches[0]
            page = next((p for p in pages if p["url"]==new),None)
            if not page or not recovery.same_meeting(label,page):
                continue
            replacements[old]=new
            for parent in pages:
                parent.get("links",{}).pop(old,None)
            errors[:] = [e for e in errors if e[0]!=old]
            stats["alternateFound"]+=1
    if missing and not errors and not any(u not in seen and allowed(u) for _,u,_ in queue):
        # Rotate missing years. Extra documents have an independent completeness
        # boundary and are never merged into an incomplete primary crawl.
        candidates = [(urldefrag(s["url"]).url,s["title"]) for s in archive["sources"]
                      if s["year"] in missing and allowed(s["url"])]
        if candidates:
            offset = NOW.toordinal() % len(candidates)
            candidates = candidates[offset:] + candidates[:offset]
        alternate = [(u,t) for u,t in extra.items() if u not in seen]
        if alternate:
            offset = NOW.toordinal() % len(alternate)
            alternate = alternate[offset:] + alternate[:offset]
        todo = candidates[:1]+alternate+candidates[1:]
        while todo and stats["attempted"]<3 and len(seen)<48:
            dest,label = todo.pop(0)
            if dest in seen or not allowed(dest):
                continue
            seen.add(dest)
            stats["attempted"]+=1
            try:
                body,base = read(dest)
                page,links = recovery.source(body,base,label)
                if page:
                    supplements.append(page)
                if not page:
                    todo[:0] = [(u,t) for u,t in links if allowed(u) and u not in seen]
            except Exception:
                stats["deferred"]+=1
    return dict(code=code,attempts=len(seen),replacements=replacements,supplements=supplements,recovery=dict(stats),remaining=any(u not in seen and allowed(u) for _,u,_ in queue),checked=NOW.isoformat(timespec="seconds"),pages=pages,errors=errors)

if __name__=="__main__":
    out=Path(sys.argv[1])
    out.mkdir(parents=True,exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(32 if AUTO else 8) as pool:
        pilot = "--archive" in sys.argv
        tasks={pool.submit(collect,code,pilot) for code in SEEDS}
        for task in concurrent.futures.as_completed(tasks):
            tasks.remove(task)
            data=task.result()
            (out/(data["code"]+".json")).write_text(json.dumps(data,ensure_ascii=False))
            print(data["code"],len(data["pages"]),len(data["errors"]),flush=True)
