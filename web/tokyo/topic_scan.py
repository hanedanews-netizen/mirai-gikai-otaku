"""全国の議案名・巡回済み本文と追加資料を同一規則で確認。公開用の原稿は変更しない。"""
import argparse
import hashlib
import json
import os
import re
import tempfile
from collections import Counter
from datetime import datetime
from dataclasses import replace
import time
from pathlib import Path
from zoneinfo import ZoneInfo

from collect import Config, collect_one
from collect.extract import candidates, normalize
from collect.facilities import title_matches
from collect.network import host_of, safe_url

ROOT = Path(__file__).resolve().parent
CYCLE = 60


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def roster():
    seeds = load(ROOT/"councils.json")
    extra = load(ROOT/"topics"/"extra.json")
    regions = load(ROOT/"regions.json")
    if len(seeds) != 1788 or set(extra) - set(seeds):
        raise ValueError("議会の一覧が不一致")
    for code in sorted(seeds):
        ward = load(ROOT/code/"ward.json")
        if ward["code"] != code:
            raise ValueError(code)
        hosts = {host_of(url) for url in seeds[code]}
        urls = []
        for ref in extra.get(code, []):
            if host_of(safe_url(ref["source"])) not in hosts or not ref["type"]:
                raise ValueError("公式リンク元が未登録 "+code)
            urls.append(safe_url(ref["url"]))
        yield dict(code=code, name=ward["name"], pref=regions[code[:2]],
                   urls=list(dict.fromkeys(urls+seeds[code]))), ward


def title_leads(ward):
    refs = {s["url"]:s for s in ward["sources"]}
    for field in ("bills", "titleIndex"):
        for bill in ward.get(field, []):
            title = normalize(bill["name"])
            topics = []
            if re.search("[付附]帯決議", title):
                topics.append("付帯決議")
            if title_matches(title):
                topics.append("公共施設")
            for topic in topics:
                source = refs[bill["source"]]
                yield dict(topic=topic, url=source["url"], year=source["year"],
                           session=bill.get("session",source["title"]),
                           number=bill.get("number",""), title=bill["name"], method="議案名")


def page_leads(raw):
    for page in raw.get("pages", []) + raw.get("supplements", []):
        method = str(page.get("method","HTML"))
        values = {k:page[k] for k in ("title","heading","label","text","alternate","tables","notices","rows") if k in page}
        def flatten(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, (list,dict)):
                for sub in value.values() if isinstance(value, dict) else value:
                    yield from flatten(sub)
        # Never pair a facility in one row with an action in the next.
        for field, value in values.items():
            if field == "tables":
                rows = (row for table in value for row in table)
            elif isinstance(value, list):
                rows = iter(value)
            else:
                rows = (value,)
            for row in rows:
                for number, text in enumerate(" ".join(flatten(row)).split("\f"), 1):
                    if not text:
                        continue
                    pdf = page.get("pdf") and field in ("text", "alternate")
                    for hit in candidates(text, number if pdf else None, method):
                        yield dict(url=page["url"], checked=raw["checked"],
                                   sha256=page.get("digest",""), **hit)


def allowance(raw):
    if raw.get("errors") or raw.get("remaining"):
        return 0
    n = raw.get("attempts")
    return min(20,48-n) if type(n) is int and 0 <= n <= 48 else 0


def lead_id(code, item):
    fields = (code, *(normalize(str(item.get(k,""))) for k in
                      ("topic","url","year","session","number","title","page","excerpt")))
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def daily_documents(row, cfg):
    """Check newly linked portals only with verified anchors and remaining allowance."""
    from collect.network import Client
    from official_links import audit
    client = Client(cfg.cache_dir, cfg.delay, cfg.timeout, cfg.max_bytes)
    deadline = time.monotonic()+cfg.max_seconds
    docs = list(collect_one(row, cfg, client=client))
    remaining = cfg.limit-client.sent
    if remaining >= 3 and any(doc["status"]=="out_of_scope" for doc in docs):
        code=row["code"]
        registry={code:dict(name=row["name"],prefecture=row["pref"])}
        links,_,_=audit(docs,cfg.cache_dir,load(ROOT/"councils.json"),load(ROOT/"topics"/"extra.json"),registry)
        urls=[item["url"] for item in links.get(code,[])]
        seconds=deadline-time.monotonic()
        if urls and seconds>=4:
            follow=replace(cfg,limit=remaining,max_seconds=seconds)
            docs.extend(collect_one(dict(row,urls=urls),follow,client=client))
    yield from docs


def run(output, scan=None, daily=False, state=None):
    if daily and scan is None:
        raise ValueError("追加取得には当日の巡回記録が必要")
    output = output.resolve()
    if output.is_relative_to(ROOT.parents[1]):
        raise ValueError("確認待ち資料の保存先はソースツリーの外に指定")
    output.mkdir(mode=0o700,parents=True,exist_ok=True)
    day = datetime.now(ZoneInfo("Asia/Tokyo")).date().toordinal()
    history = load(state) if state and state.is_file() else {}
    hashes = history.get("hashes", {})
    retry = history.get("retry", {})
    # Retry temporary failures after at least two dates; do not retry access restrictions early.
    due = {code for date,code in sorted((v,k) for k,v in retry.items() if v<=day)[:5]}
    counts = Counter()
    def observe(code, url, current):
        if not current or not url:
            return
        key=hashlib.sha256((code+"\0"+url).encode()).hexdigest()
        if key in hashes and hashes[key][0]!=current:
            counts["changed_sources"]+=1
        hashes[key]=[current,day]
    by_topic = {"公共施設":set(), "付帯決議":set()}
    def emit(file, row):
        print(json.dumps(row,ensure_ascii=False,separators=(",",":")),file=file)
    # Keep only council codes and counts in the public runner's log.
    pending = Counter()
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        tmp = Path(tmp)
        with (tmp/"seeds.jsonl").open("w") as seeds, (tmp/"review.jsonl").open("w") as review, (tmp/"status.jsonl").open("w") as status:
            for i,(row,ward) in enumerate(roster()):
                code = row["code"]
                counts["councils"] += 1
                emit(seeds,row)
                seen = set()
                def add(item):
                    key = lead_id(code,item)
                    if key in seen:
                        return
                    seen.add(key)
                    emit(review,dict(id=key,code=code,review_required=True,**item))
                    counts["titles" if item["method"]=="議案名" else "passages"] += 1
                    if item["method"]=="議案名":
                        by_topic[item["topic"]].add(code)
                    else:
                        pending[code] += 1
                for item in title_leads(ward):
                    add(item)
                if scan is None:
                    continue
                raw = load(scan/(code+".json"))
                if raw["code"]!=code:
                    raise ValueError(code)
                for data in raw.get("pages", [])+raw.get("supplements", []):
                    observe(code,data.get("url"),data.get("digest"))
                for item in page_leads(raw):
                    add(item)
                if not daily or (i%CYCLE != day%CYCLE and code not in due):
                    continue
                budget = allowance(raw)
                if budget < 3:
                    retry[code]=day+3
                    counts["held"] += 1
                    emit(status,dict(code=code,status="held"))
                    continue
                counts["extra"] += 1
                cfg = Config(cache_dir=output/"cache",limit=budget,max_seconds=55,
                             timeout=10,ocr_pages=4,max_pages=60)
                retry.pop(code,None)
                for doc in daily_documents(row,cfg):
                    if doc["status"] in {"network_error","timeout","tls_error","time_limit"}:
                        retry[code]=day+3
                    if doc["status"] in {"ok","partial"}:
                        observe(code,"collect:"+doc["url"],doc["sha256"])
                    hits = doc.pop("hits")
                    emit(status,doc)
                    counts["extra_docs_"+doc["status"]] += 1
                    for hit in hits:
                        add(dict(url=doc["url"],checked=doc["checked_at"],sha256=doc["sha256"],
                                 source_url=doc["source_url"],kind=doc["kind"],**hit))
        for f in tmp.iterdir():
            os.replace(f,output/f.name)
    if state and daily:
        state.parent.mkdir(mode=0o700,exist_ok=True,parents=True)
        from collect.network import atomic_json
        # Only URL hashes, document digests, observation days and council codes persist here.
        atomic_json(state,dict(hashes={k:v for k,v in hashes.items() if v[1]>=day-120},retry=retry))
    for topic,codes in by_topic.items():
        counts[topic+"（議案名・団体数）"]=len(codes)
    for code in sorted(pending):
        print("TOPIC_REVIEW",code,pending[code])
    return counts


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--scan-dir", type=Path)
    p.add_argument("--daily", action="store_true")
    p.add_argument("--state",type=Path)
    a = p.parse_args()
    print(json.dumps(run(a.output,a.scan_dir,a.daily,a.state),ensure_ascii=False,sort_keys=True))
