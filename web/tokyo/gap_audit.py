"""Check search retention and report actual per-year coverage from a built index."""
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo


def load_index(path):
    data=json.loads(Path(path).read_bytes())
    registry=set(data["councils"])
    if len(registry)!=1788:
        raise ValueError("incomplete registry")
    rows=Counter((year, code, number, name, data["urls"][i], kind)
                 for year, code, number, name, i, kind in data["rows"])
    if any(key[1] not in registry for key in rows):
        raise ValueError("unknown owner")
    return registry,rows


def report(registry,rows,now):
    spans={c:set() for c in registry}
    for year,code,*_ in rows:
        end=now.year-int(code in ("13107","13118") and now.month<4)
        if end-5<=year<=end:spans[code].add(year)
    return spans


def audit(previous,current,*,strict=False,supplement=False):
    registry,before=load_index(previous)
    current_registry,after=load_index(current)
    if registry!=current_registry:
        raise ValueError("registry changed")
    now=datetime.now(ZoneInfo("Asia/Tokyo"))
    old=report(registry,before,now)
    new=report(registry,after,now)
    if strict:
        if before-after:
            raise ValueError("previous titles changed during backfill")
        changes=json.loads(Path(__file__).with_name("supplement_backfill.json" if supplement else "gap_backfill.json").read_bytes())
        expected=Counter()
        retained=set()
        for code,entry in changes.items():
            patch=entry["patch"]
            ward=json.loads((Path(__file__).parent/code/"ward.json").read_bytes())
            years={s["url"]:s["year"] for s in ward["sources"]}
            for t in patch["titleIndex"]:
                if set(t)!={"source","number","name"}:
                    raise ValueError("unexpected decision field")
                key=(years[t["source"]],code,t["number"],t["name"],t["source"],"candidate")
                # A follow-up can extend the same recovery batch. A prior
                # council must already have all its original candidate rows.
                if supplement and key in before and key not in retained:
                    retained.add(key)
                    continue
                if key in before or key in expected or key[0] in old[code]:
                    raise ValueError("duplicate or non-gap title")
                expected[key]+=1
        if {row[1] for row in retained} & {row[1] for row in expected}:
            raise ValueError("partially applied council supplement")
        if after-before!=expected:raise ValueError("index change differs from reviewed additions")
        print("Original titles retained",before.total(),"candidate additions",expected.total())
    print("GAP_AUDIT",json.dumps(dict(total=after.total(),
        complete=sum(len(s)==6 for s in new.values()),
        partial=sum(0<len(s)<6 for s in new.values()),
        empty=sum(not s for s in new.values()),
        improved=sum(bool(new[c]-old[c]) for c in registry),
        newlyComplete=sum(len(v)==6 and len(old[c])<6 for c,v in new.items()),
        addedYears=sum(len(new[c]-old[c]) for c in registry),
        missingYears=sum(6-len(v) for v in new.values()),
        lostYears=sum(len(old[c]-new[c]) for c in registry))))


if __name__=="__main__":
    audit(sys.argv[1],sys.argv[2],strict="--strict" in sys.argv,supplement="--supplement" in sys.argv)
