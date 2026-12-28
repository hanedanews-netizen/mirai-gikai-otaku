"""Sort a ward archive. Explicit dates and verified session sequences take precedence."""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
KANJI = str.maketrans("一二三四五六七八九", "123456789")
ACTIVE = {"preparing": "提出予定", "introduced": "審議中"}
EXPLICIT = ("承認","同意","認定","適任","原案同意","原案認定","原案承認","原案可決及び認定","撤回","取下げ","延期","廃案")
FINAL = {"enacted": "可決", "rejected": "否決",**{value:value for value in EXPLICIT}}


def number(value):
    match = re.search(r"\d+", value.translate(KANJI))
    return int(match[0]) if match else 0


def sequence(item, code):
    if "sequence" in item:
        return item["sequence"]
    title = item["title"].translate(KANJI)
    if "だより" in title:
        return -1
    month = re.search(r"(\d+)月", title)
    if code in ("13107","13118","13105") and month:
        m = int(month[1])
        return m + (12 if "年度" in title and m<4 else 0)
    if code=="13117":
        match=re.search("gian([0-9]{3})-",item["url"])
        if match:return int(match[1])
    sessions = re.findall(r"第(\d+)回[^第]{0,9}?(定例|臨時)", title)
    if not sessions:return 0
    return max(int(i)*2+(kind=="臨時") for i,kind in sessions)


def sort_ward(w):
    sources = {s["url"]:s for s in w["sources"]}
    code = w["code"]
    if len(sources)!=len(w["sources"]):raise ValueError("duplicate source")
    approved={urlsplit(x).netloc for x in json.loads((ROOT/"councils.json").read_text())[code]}
    for s in sources.values():
        p=urlsplit(s["url"])
        if p.scheme!="https" or p.netloc not in approved:raise ValueError(s["url"])
        if code=="13112" and s["year"]==2026 and "第3回区議会臨時会" in s["title"]:
            s["sequence"]=9 # 12月22日、第4回定例会より後
    def key(s):
        # Preserve council-specific chronology. Within a period prefer the later dated item.
        date = re.search(r"(\d{1,2})月(\d{1,2})日",s["title"])
        day = int(date[1])*100 + int(date[2]) if date else 0
        return s["year"],sequence(s,code),day
    def billkey(b):
        s=sources[b["source"]]
        if b["year"]!=s["year"] or b["status"] not in ACTIVE|FINAL:raise ValueError(b)
        if b["status"] in ACTIVE:
            evidence=urlsplit(b.get("evidence") or "")
            if not b.get("verified") or evidence.scheme!="https" or evidence.netloc not in approved:
                raise ValueError("unverified status")
        date=re.search(r"(\d+)月(\d+)日",b["result"])
        year, period, day = key(s)
        if date:
            month = int(date[1])
            if code in ("13107","13118") and month < 4:
                month += 12
            day = month*100 + int(date[2])
        return year, period, day, number(b["number"])
    w["sources"].sort(key=key,reverse=True)
    w["bills"].sort(key=billkey,reverse=True)
    if "titleIndex" in w:
        for t in w["titleIndex"]:
            if not t["name"].strip() or t["source"] not in sources or "status" in t:
                raise ValueError(t)
        w["titleIndex"].sort(key=lambda t: (*key(sources[t["source"]]), number(t["number"])),reverse=True)
    return w


if __name__=="__main__":
    for path in sorted(ROOT.glob("[0-9][0-9][0-9][0-9][0-9]/ward.json")):
        ward=sort_ward(json.loads(path.read_text()))
        print(ward["code"],(ward["sources"] or [{"title":"未収録"}])[0]["title"][:19],(ward["bills"] or [{}])[0].get("number",""))
        path.write_text(json.dumps(ward,ensure_ascii=False,indent=2)+"\n")
