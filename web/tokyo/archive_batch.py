"""Offline annual replay. Run on restored wards with a fresh private run directory.
GIKAI_DAILY=1 python archive_batch.py /tmp/annual-run 2026
The output is for review only and must never be copied to the public export.
"""
import gzip
import json
import os
import time
from pathlib import Path

from crawl import collect, AUTO, ROOT, SEEDS, NOW
from discovery import apply_discovery
from frontier import reconcile
from integrity import validate
from recovery import coverage, sparse


def run(directory,end):
    if not AUTO or end!=NOW.year-1 or directory.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("require daily mode, last complete year and private external storage")
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    os.environ["GIKAI_FRONTIER"]=str(directory/"queue")
    years=range(end,end-5,-1)
    for code in sorted(SEEDS):
        if not code.endswith("000"):continue
        w=json.loads((ROOT/code/"ward.json").read_text())
        counts=coverage(w,end)
        if not any(sparse(w,counts[y]) for y in years):continue
        pages={}
        for y in years:
            path=directory/f"{code}-{y}.gz"
            if not path.exists():
                data=collect(code,explore=True,snapshot=w,previous=set(),focus=y)
                tmp=path.with_suffix(".tmp")
                tmp.write_bytes(gzip.compress(json.dumps(data,ensure_ascii=False).encode()))
                tmp.replace(path)
                time.sleep(2)
            data=json.loads(gzip.decompress(path.read_bytes()))
            if data["code"]!=code:raise ValueError(code)
            for page in data["pages"]:pages.setdefault(page["url"],page)
            print(code,y,len(data["pages"]),data["errors"],flush=True)
        raw=dict(code=code,checked=NOW.date().isoformat(),pages=list(pages.values()),archived=True,external=[])
        updated=apply_discovery(w,raw)
        validate(updated)
        report=dict(before=counts,after=coverage(updated,end),observed=reconcile(updated,raw["pages"]),ward=updated)
        (directory/(code+".review")).write_text(json.dumps(report,ensure_ascii=False))


if __name__=="__main__":
    import sys
    run(Path(sys.argv[1]),int(sys.argv[2]))
