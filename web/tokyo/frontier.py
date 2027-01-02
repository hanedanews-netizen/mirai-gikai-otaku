"""Bounded archive frontier. Only public same-origin navigation, no credentials."""
import json, os, re, hashlib
from pathlib import Path
from urllib.parse import urlsplit
from collections import Counter

def digest(u):
    return hashlib.sha256(u.encode()).hexdigest()

def public(u,allowed):
    try:
        parsed=urlsplit(u)
        return (len(u)<=650 and parsed.scheme=="https" and parsed.username is None
                and not re.search(r"(?i)(session|token|auth|password|signature|[?&]key=)",u)
                and not parsed.fragment and allowed(u))
    except ValueError:
        return False

def enabled():
    return bool(os.getenv("GIKAI_FRONTIER"))


class Frontier:
    def __init__(self,code,allowed,ordinal,queue):
        self.allowed=allowed
        self.today=ordinal
        self.recent={}
        self.path=None
        root=os.getenv("GIKAI_FRONTIER")
        if not root or not code.endswith("000") or not re.fullmatch(r"\d{5}",code):return
        self.path=Path(root)/(code+".json")
        try:
            if self.path.stat().st_size>500000:return
            data=json.loads(self.path.read_bytes())
            self.recent={k:v for k,v in data["visited"].items() if type(v)==int and 0<=ordinal-v<28}
            for u,rank,label,context,depth in data["queue"]:
                if (isinstance(u,str) and public(u,allowed) and isinstance(label,str) and isinstance(context,str)
                    and type(rank)==int and type(depth)==int and -5<=rank<=8 and 0<=depth<=8):
                    queue.setdefault(u,(rank,label[:165],context[:100],depth))
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            return

    def save(self,queue,pages,priority):
        if not self.path:return
        for p in pages:
            self.recent[digest(p["url"])]=self.today
        pending=[]
        for u in sorted(queue,key=priority):
            if not public(u,self.allowed):continue
            rank,label,context,depth=queue[u]
            pending.append([u,rank,label[:165],context[:100],depth])
            if len(pending)>=180:break
        data=dict(visited=dict(list(self.recent.items())[-500:]),queue=pending)
        self.path.parent.mkdir(exist_ok=True,parents=True)
        tmp=self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data,ensure_ascii=False))
        tmp.replace(self.path)

def audit(w,first,last):
    refs={s["url"]:s for s in w["sources"]}
    byyear=Counter()
    ids=set()
    for b in w["bills"]+w.get("titleIndex",[]):
        s=refs[b["source"]]
        y=s["year"]
        if first<=y<=last:
            byyear[y]+=1
            if b.get("number"):ids.add((y,s["title"],b["number"]))
    return {y:dict(titles=byyear[y],numbered=sum(i[0]==y for i in ids),
                   status="indexed" if byyear[y] else "unindexed") for y in range(first,last+1)}


def reconcile(ward,pages):
    """Reconcile only observed identifiers. Never extrapolate missing serials."""
    from annual_register import rows, contents
    from integrity import normalize
    refs={s["url"]:s for s in ward["sources"]}
    indexed=set()
    for b in ward["bills"]+ward.get("titleIndex",[]):
        indexed.add((b["source"],normalize(b["number"]),normalize(b["name"])))
    seen=set()
    result=[]
    for page in pages:
        try:
            doc=rows(page,ward) or contents(page,ward)
            if not doc:continue
            session=doc["session"]
            context=normalize(page.get("label","")+page.get("title",""))
            tags=re.findall("知事提出|議員提出|追加提出|臨時会|定例会|継続審査",context)
            for number,title,_ in doc["rows"]:
                key=(doc["year"],normalize(number),normalize(title))
                url=doc["url"]
                if key in seen:state="repeat"
                elif (url,*key[1:]) in indexed and refs[url]["year"]==key[0]:state="indexed"
                else:state="review"
                seen.add(key)
                result.append([key[0],session,sorted(set(tags)),number,digest(url),state])
        except (ValueError,TypeError,IndexError,KeyError,AttributeError):
            continue
    return result
