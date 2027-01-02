"""Independent, dated title evidence for gaps in the published index.

Only save candidate names and a direct official URL. Never infer a vote from
the neighbouring column or invent calendar years from the budget year.
"""
from collections import defaultdict
from copy import deepcopy
import re
from urllib.parse import urlsplit

from archive_titles import END, explicit_year, duplicate_alias, valid_name
from integrity import normalize, validate
from recovery import gaps
import gap_html
import gap_pdf
import gap_grid
import gap_bulletin


def inline(page, ward):
    """Numbered lists outside a table, on a dated plenary page."""
    if not page.get("itemLines") or page.get("pdf") or page.get("more"):
        return
    header=normalize(page.get("title",""))
    if not gap_html.SESSION.search(header) or ward["name"] not in header:
        return
    if re.search("発言|提案理由|要旨|説明|議事録|会議録|質疑|審査報告|委員会|予定|議会だより|広報|速報|模擬",header):
        return
    years=explicit_year(header)
    if len(years)!=1 or explicit_year(page.get("label",""))-years:
        return
    year=years.pop()
    if any(explicit_year(h)-{year} for h in page.get('heading',[]) if gap_html.SESSION.search(h)):
        return
    rows={}
    for item in page["itemLines"]:
        line=gap_html.ATTACH.sub("",normalize(item))
        m=gap_html.NUMBER.match(line)
        if not m:continue
        n=m[0]
        name=line[m.end():].lstrip("・:：_")
        if (not END.search(name) or not gap_html._title(name,year)
                or gap_html.NUMBER.search(name) or gap_pdf.BAD.search(name)
                or re.search("^(?:は|と同様|に係|に対|に関|の|を|説明)|概要|議案説明|のうち|付帯決議|附帯決議|決議を求め",name)):
            continue
        if n in rows and rows[n]!=name:return
        rows[n]=name
    if not 2<=len(rows)<=500:return
    return dict(url=page["url"],year=year,session=str(year)+"年本会議資料",
                rows=[[n,t,""] for n,t in rows.items()])


def recover(ward, result, end):
    """Reconcile competing identities before merging a complete, dated source."""
    from daily import CODES, merge
    code=ward["code"]
    if result.get("code")!=code or code in ("13107","13118"):
        return ward
    missing=gaps(ward,end)
    if not missing:return ward
    hosts={urlsplit(u).netloc for u in CODES[code]}
    candidates={}
    conflicts=set()
    for p in result["pages"]:
        try:
            u=p["url"]
            link=urlsplit(u)
            if (link.scheme!="https" or link.netloc not in hosts or link.username is not None
                    or re.search(r"(?i)[?&](?:auth|session|token|key|password)=",u)
                    or p.get("more") or p.get("office")):
                continue
            if p.get("pdf"):
                doc=(gap_pdf.extract(p,ward) or gap_grid.extract(p,ward)
                     or gap_bulletin.extract(p,ward) or gap_pdf.repeated_agenda(p,ward))
            else:
                doc=gap_html.extract(p,ward) or inline(p,ward)
            if not doc or doc["year"] not in missing or doc["url"]!=u:continue
            if any(not n or status or not valid_name(t) for n,t,status in doc["rows"]):continue
            if u in candidates and doc!=candidates[u]:conflicts.add(u)
            candidates[u]=doc
        except (TypeError,IndexError,KeyError,ValueError):
            continue
    # Check same year, issuer and number across the whole batch, including
    # declarations that differ from another reading of the same document.
    identities=defaultdict(set)
    sources={s["url"]:s["year"] for s in ward["sources"]}
    for b in ward["bills"]+ward.get("titleIndex",[]):
        if b["number"]:
            identities[sources[b["source"]],normalize(b["number"])].add(normalize(b["name"]))
    for doc in candidates.values():
        for n,t,_ in doc["rows"]:
            identities[doc["year"],n].add(t)
    updated=ward
    for u,doc in sorted(candidates.items(),key=lambda pair:(-len(pair[1]["rows"]),pair[0])):
        if u in conflicts or any(len(identities[doc["year"],n])>1 for n,t,_ in doc["rows"]):continue
        if duplicate_alias(updated,[doc]):continue
        try:
            candidate=merge(deepcopy(updated),[doc],result["checked"][:10])
            validate(candidate)
        except (TypeError,IndexError,KeyError,ValueError):
            continue
        if candidate!=updated:
            candidate["checked"]=result["checked"][:10]
            updated=candidate
    return updated
