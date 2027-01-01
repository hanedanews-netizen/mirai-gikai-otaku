"""Cross-check the per-council HTML, national comparison file, original rows and dates."""
import json
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve().parent

def read(p):
    return json.loads(p.read_text(encoding="utf-8"))

def snapshot(codes):
    gifts = read(HERE / "donation/data.json")
    people = read(HERE / "population/data.json")
    joint = read(HERE / "population/hamadori.json")
    index = read(HERE.parent / "out/insights.json")
    assert index["version"] == 1
    table = index["comparison"]
    assert set(gifts) == set(codes) == set(people) == set(table)
    assert {c for c,p in people.items() if p is None} == set(joint["members"])
    return gifts,people,joint,table,read(HERE / "donation/sources.json"),read(HERE / "population/sources.json")

def validate_display(data,code,detail,props):
    gifts,people,joint,table,gs,ps=data
    g=gifts[code]
    group=people[code] is None
    p=joint if group else people[code]
    published=props["figures"]
    assert published["joint"] is group and published["population"]==p and published["gift"]==g,code
    wanted={k:g[k] for k in ("received","cost","deduction","proxy")}
    wanted["people"]=None if group else [p[k] for k in ("total","young","older")]
    assert table[code]==wanted,code
    figures=detail.find(id="insights")
    values={n["data-amount"]:n.get_text(strip=True) for n in figures.find_all(attrs={"data-amount":True})}
    for k in ("received","cost","portal","deduction","proxy"):
        if k=="proxy" and not g[k]:
            assert k not in values
            continue
        expected="都道府県は集計対象外" if g[k] is None else f'{g[k]:,}円'
        assert values[k]==expected,(code,k)
    if not g["received"]:
        assert "算出せず" in figures.find(attrs={"data-ratio":"cost"}).text
    hrefs={a["href"]:a.text for a in figures.find_all("a")}
    for k in ("received","cost","portal"):
        assert gs["receipt"]["columns"][k]+str(g["row"]) in hrefs[gs["receipt"]["url"]],code
    if g["taxRow"] is not None:
        assert "BE"+str(g["taxRow"]) in hrefs[gs["tax"]["url"]],code
    else:
        assert gs["tax"]["url"] not in hrefs
    assert figures.find(attrs={"data-region":True})["data-region"]==("joint" if group else "local")
    for k in ("total","young","older"):
        series=figures.find(attrs={"data-series":k})
        assert [b.text for b in series.find_all("b")]==[f"{n:,}人" for n in p[k]],(code,k)
        assert all(col+str(p["row"]) in hrefs[ps[k]["url"]] for col in ["E","I","K"])
    docs=props["ward"]["sources"]
    entries=props["entries"]
    names=Counter(docs[x[0]]["year"] for x in entries+props["names"])
    results=Counter(docs[x[0]]["year"] for x in entries if x[5] not in ("introduced","preparing","candidate"))
    periods=detail.find(id="coverage").find_all("li")
    assert [int(n["data-year"]) for n in periods]==list(range(props["endYear"],props["endYear"]-6,-1))
    for row in periods:
        year=int(row["data-year"])
        dates=[s["checked"] for s in docs if s["year"]==year]
        assert (int(row["data-docs"]), int(row["data-names"]),int(row["data-results"]))==(len(dates),names[year],results[year]),code
        assert (max(dates) if dates else "確認日不明") in row.text,code
