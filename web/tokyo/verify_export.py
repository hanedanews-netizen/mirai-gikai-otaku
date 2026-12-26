"""Check every exported page and link before deploying, without a development server."""
import json
from pathlib import Path
from bs4 import BeautifulSoup

root = Path(__file__).resolve().parent
regions = json.loads((root/"regions.json").read_text())
codes = json.loads((root/"councils.json").read_text())

def page(code):
    return BeautifulSoup((root/"out"/code/"index.html").read_text(), "html.parser")

def links(doc, selector):
    return {a["href"]: a.get_text(strip=True) for a in doc.select(selector)}

def verify():
    top = links(page(""), ".prefectures a")
    assert len(top) == len(regions) == 7
    seen = set()
    for pref, name in regions.items():
        url = f"/gikai/{pref}/"
        assert name in top[url]
        doc = page(pref)
        assert name in doc.h1.text
        items = links(doc, ".grid a")
        assert len(items)==len(doc.select(".grid a"))==sum(c.startswith(pref) for c in codes)
        for code in codes:
            if not code.startswith(pref):continue
            w = json.loads((root/code/"ward.json").read_text())
            assert w["name"] in items[f"/gikai/{code}/"]
            detail = page(code)
            assert w["name"] in detail.h1.text
            assert url in links(detail,"header a")
            assert w["url"] in links(detail,".hero a")
            props = json.loads(detail.select_one("#__NEXT_DATA__").string)["props"]["pageProps"]
            assert props["ward"]["sources"] == w["sources"]
            assert len(props["entries"]) == len(w["bills"])
            if w["bills"] and w["bills"][0]["year"]==w["sources"][0]["year"]:
                assert w["bills"][0]["name"] in detail.summary.text,code
            if not w["sources"]:assert "未収録" in detail.select_one(".notice").text
            seen.add(code)
    assert seen == set(codes) and len(seen)==316
    print("Verified 7 prefectures and 316 municipalities")

if __name__ == "__main__":
    verify()
