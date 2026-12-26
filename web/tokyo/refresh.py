"""Stage reviewable daily changes from crawl.py. Stop before deployment on invalid records."""
import json, re, sys, hashlib
from pathlib import Path
from order import ROOT, sort_ward

def save(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")

def update(folder):
    baseline=ROOT/"fingerprints.json"
    previous=json.loads(baseline.read_text()) if baseline.exists() else {}
    changes={}
    staged={}
    for code,seeds in json.loads((ROOT/"councils.json").read_text()).items():
        path=ROOT/code/"ward.json"
        w=json.loads(path.read_text())
        d=json.loads((folder/(code+".json")).read_text())
        if d["code"]!=code or w["code"]!=code:
            raise ValueError("ward mismatch: "+code)
        failed={url for url,_ in d["errors"]}
        pages={p["url"]:p for p in d["pages"] if p["url"] not in failed}
        if not pages and not failed:
            raise ValueError("no crawl results: "+code)
        checked=d["checked"][:10]
        if seeds[0] in pages and not failed:
            w["checked"]=checked
        if code=="13107":
            w["agenda"]=next(u for u in seeds if "/yoteianken/" in u)
        changed=[]
        for url,p in pages.items():
            fields={k:v for k,v in p.items() if k not in ("digest","label")}
            if p.get("pdf"):fields={"url":url,"pdf":True,"digest":p["digest"]}
            key=hashlib.sha256(url.encode()).hexdigest()
            digest=hashlib.sha256(json.dumps(fields,sort_keys=True).encode()).hexdigest()
            if previous.get(key)!=digest:changed.append(url)
            previous[key]=digest
            for s in w["sources"]:
                if s["url"]==url:s["checked"]=checked
        if changed or d["errors"]:changes[code]={"changed":changed,"errors":d["errors"]}
        staged[path]=sort_ward(w)
    for path,ward in staged.items():
        save(path,ward)
    save(folder/"review.json",changes)
    save(baseline,previous)

if __name__=="__main__":update(Path(sys.argv[1]))
