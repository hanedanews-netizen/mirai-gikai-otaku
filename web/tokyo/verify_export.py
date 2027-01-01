"""Check every exported page and link before deploying, without a development server."""
import json
from pathlib import Path
from bs4 import BeautifulSoup
from integrity import validate
from insights.verify import snapshot,validate_display

root = Path(__file__).resolve().parent
regions = json.loads((root/"regions.json").read_text())
codes = json.loads((root/"councils.json").read_text())

def page(code):
    return BeautifulSoup((root/"out"/code/"index.html").read_text(), "html.parser")

def links(doc, selector):
    return {a["href"]: a.get_text(strip=True) for a in doc.select(selector)}

def verify():
    figures=snapshot(codes)
    assert page('').find(id='insights')
    finder=json.loads(page("").select_one("#__NEXT_DATA__").string)["props"]["pageProps"]["councils"]
    assert len(finder)==len(codes) and set(dict(finder))==set(codes)
    assert page("").select_one("details#topics")
    top = links(page(""), ".prefectures a")
    assert len(top) == len(regions) == 47
    index = json.loads((root/"out/titles.json").read_text())
    assert set(index["councils"]) == set(codes)
    from collections import Counter
    expected = Counter()
    seen = set()
    sites=json.loads((root/"other-sites.json").read_text())
    assert all(x["code"] in codes for x in sites)
    for pref, name in regions.items():
        url = f"/gikai/{pref}/"
        assert name in top[url]
        doc = page(pref)
        assert doc.find(id="insights"),pref
        assert name in doc.h1.text
        resource=json.loads(doc.select_one("#__NEXT_DATA__").string)["props"]["pageProps"]["resource"]
        assert len(resource["amounts"])==sum(c.startswith(pref) for c in codes)
        assert all(r[0].startswith(pref) for r in resource["reviewed"])
        assert doc.select_one("#topics") and all(a["href"].startswith("../"+pref) for a in doc.select("#topics .topic-row a"))
        section=doc.select_one(".other-sites")
        assert section and not section.select("[hidden], button, details"),pref
        actual=Counter((a.parent["data-place"],a["href"],a.strong.text.removesuffix(" ↗")) for a in section.select("nav a"))
        assert actual==Counter((s["code"],s["url"],s["name"]) for s in sites if s["code"].startswith(pref)),pref
        items = links(doc, ".assembly a, .grid a")
        assert len(items)==len(doc.select(".assembly a, .grid a"))==sum(c.startswith(pref) for c in codes)
        for code in codes:
            if not code.startswith(pref):continue
            w = json.loads((root/code/"ward.json").read_text())
            assert w["name"] in items[f"/gikai/{code}/"]
            detail = page(code)
            assert w["name"] in detail.h1.text
            assert detail.title and w["name"] in detail.title.get_text()
            assert detail.select_one("link[rel=canonical]")["href"] == f"https://hanedanews.com/gikai/{code}/"
            assert len(detail.select(".coverage li")) == 6
            assert url in links(detail,"header a")
            assert w["url"] in links(detail,".hero a")
            props = json.loads(detail.select_one("#__NEXT_DATA__").string)["props"]["pageProps"]
            assert len(detail.select("#topics .budget-pair .budget-year"))==2 and len(props["resource"]["yearsData"])==2
            assert all(r["code"]==code for r in props["resource"]["records"])
            validate(w, props["fiscal"])
            validate_display(figures,code,detail,props)
            assert props["ward"]["sources"] == w["sources"]
            assert len(props["entries"]) == len(w["bills"])
            assert "議案名検索" in [b.text for b in detail.select("button")]
            assert detail.select_one("#topics .budget-pair") and len(detail.select("#topics .budget-pair .budget-year"))==2,code
            assert len(detail.select("#topics .decision"))==len(props["resource"]["records"]),code
            refs = {s["url"]:i for i,s in enumerate(w["sources"])}
            assert props["names"] == [[refs[t["source"]], t["number"], t["name"]] for t in w.get("titleIndex",[])]
            for b in w["bills"] + w.get("titleIndex",[]):
                year = w["sources"][refs[b["source"]]]["year"]
                expected[year, code, b["number"], b["name"], b["source"],b.get("status","candidate")] += 1
            end = props["endYear"]
            years = list(range(end, end-6, -1))
            card=doc.select_one(f'[data-council="{code}"]')
            assert dict(finder)[code]==w["name"]
            total=sum(w["sources"][refs[b["source"]]]["year"] in years for b in w["bills"]+w.get("titleIndex",[]))
            assert int(card["data-count"])==total and len(card.select(".periods div"))==6,code
            buttons = detail.select(".years button")
            assert buttons[0].text == "直近6年分" and buttons[0]["aria-pressed"] == "true", code
            assert all(str(y) in {b.text[:4] for b in buttons} for y in years), code
            docs = [s for s in w["sources"] if s["year"] in years]
            bills = [b for b in w["bills"] if b["year"] in years]
            if bills and bills[0]["year"] == docs[0]["year"]:
                shown = detail.select("details:not(.coverage):not(.topic-sheet):not(.budget-history):not(.stat-sheet) summary")
                assert len(shown)==min(20,len(bills)), code
                assert all(b["name"] in tag.text and str(b["year"]) in tag.small.text for b,tag in zip(bills,shown)),code
                assert detail.select_one(".record")["href"] == docs[0]["url"],code
            elif docs:
                assert [a["href"] for a in detail.select(".record")] == [s["url"] for s in docs],code
            assert [s["year"] for s in docs]==sorted((s["year"] for s in docs), reverse=True), code
            assert [b["year"] for b in bills]==sorted((b["year"] for b in bills), reverse=True), code
            if not w["sources"]:assert "未収録" in detail.select_one(".notice").text
            seen.add(code)
    assert expected == Counter((y,c,n,t,index["urls"][i],k) for y,c,n,t,i,k in index["rows"])
    regional=Counter()
    for pref in regions:
        part=json.loads((root/"out/regions"/(pref+".json")).read_text())
        assert part["councils"]=={k:v for k,v in index["councils"].items() if k.startswith(pref)}
        for y,c,n,t,i,k in part["rows"]:
            assert c.startswith(pref)
            regional[y,c,n,t,part["urls"][i],k]+=1
    assert regional==expected
    assert seen == set(codes) and len(seen)==1788
    print(f"Verified {len(regions)} prefectures and {len(codes)} councils")

if __name__ == "__main__":
    verify()
