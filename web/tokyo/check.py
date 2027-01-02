"""Run with python check.py http://127.0.0.1:8000/gikai/ and Playwright."""
import json
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

base = sys.argv[1].rstrip("/") + "/"
errors = []
with sync_playwright() as automation:
    browser = automation.chromium.launch(executable_path="/usr/bin/chromium")
    page = browser.new_page(viewport={"width": 1280, "height": 1000})
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda r: errors.append(r.url) if r.status >= 400 else None)
    page.goto(base, wait_until="networkidle")
    page.fill("#find-place", "府中市")
    assert set(page.locator(".place-results a").evaluate_all("links=>links.map(a=>a.href)"))=={base+"13206/",base+"34208/"}
    page.fill("#find-place", "あま市")
    assert page.locator(".place-results a").get_attribute("href")=="/gikai/23237/"
    page.fill("#find-place", "")
    page.fill("input[name=keyword]", "大田区　補正予算")
    page.get_by_role("button", name="検索", exact=True).click()
    page.wait_for_selector(".name-hit")
    assert all("大田区" in t and "補正予算" in t for t in page.locator(".name-hit").all_inner_texts())
    codes = json.loads((Path(__file__).parent / "councils.json").read_text())
    regions = json.loads((Path(__file__).parent / "regions.json").read_text())
    for area in ("北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県"):
        page.fill("input[name=keyword]", area + " 補正予算")
        page.get_by_role("button", name="検索", exact=True).click()
        page.locator(".name-hit small").filter(has_text=area).first.wait_for(timeout=8000)
        hits = page.locator(".name-hit").all_inner_texts()
        assert hits and all(area in t and "補正予算" in t for t in hits)
    assert len(codes) == 1788 and len(regions) == 47
    assert page.locator(".prefectures a").count() == 47
    for pref in sorted(regions):
        link = page.locator(".prefectures a").filter(has_text=regions[pref])
        assert link.evaluate("a => a.href") == f"{base}{pref}/"
        link.click()
        page.wait_for_url(f"{base}{pref}/")
        page.locator(".grid a").first.wait_for()
        links = page.locator(".grid a").evaluate_all("els=>els.map(el=>[el.href, el.textContent])")
        expected = {f"{base}{c}/":json.loads((Path(__file__).parent/c/"ward.json").read_text())["name"] for c in codes if c.startswith(pref) and not c.endswith("000")}
        assert page.locator(".extent .periods div").count()==6*(len(expected)+1)
        assert len(links)==len(expected) and all(expected[url] in text for url,text in links)
        assert page.locator(".assembly a").get_attribute("href")==f"/gikai/{pref}000/"
        for district, district_code, city in {
            "40": [("北九州市小倉北区","４０１０６","40100"),("福岡市博多区","４０１３２","40130")],
            "43": [("熊本市中央区","４３１０１","43100")],
            "15": [("新潟市中央区", "１５１０３", "15100")],
            "22": [("静岡市葵区", "２２１０１", "22100"), ("浜松市浜名区", "２２１３９", "22130")],
            "23": [("名古屋市中区", "２３１０６", "23100")],
            "26": [("京都市伏見区", "２６１０９", "26100")],
            "27": [("大阪市中央区", "２７１２８", "27100"), ("堺市美原区", "２７１４７", "27140")],
            "28": [("神戸市灘区", "２８１０２", "28100")],
            "33": [("岡山市北区", "３３１０１", "33100")],
            "34": [("広島市安佐南区", "３４１０５", "34100")],
        }.get(pref, []):
            for query in (district, district_code):
                page.fill("input:visible", query)
                page.wait_for_function("document.querySelectorAll('.grid a').length === 1")
                assert page.locator(".grid a").evaluate("a => a.href") == base + city + "/"
        if pref in ("01","04"):
            for query in (("札幌市中央区", "０１１０１") if pref=="01" else ("仙台市青葉区", "０４１０１")):
                page.fill("input:visible",query)
                page.wait_for_function("document.querySelectorAll('.grid a').length === 1")
                assert page.locator(".grid a").evaluate("a => a.href") == base+pref+"100/"
        if pref=="14":
            for query in ("横浜市中区","１４１０４"):
                page.fill("input:visible", query)
                assert page.locator(".grid a").evaluate("a => a.href") == base+"14100/"
        page.get_by_text("← 都道府県一覧").click()
        page.wait_for_url(base)
    page.locator(".prefectures a").filter(has_text="東京都").click()
    page.wait_for_url(base+"13/")
    for label,count in [("島しょ",9),("多摩の町村",4),("多摩の市",26),("23区",23),("すべて",62)]:
        page.get_by_role("button",name=label).click()
        assert page.locator(".grid a").count() == count
    page.fill("input:visible", "１３１１１")
    page.locator(".grid a").click()
    page.wait_for_url(base + "13111/")
    page.wait_for_selector(".years")
    assert page.get_by_role("button",name="直近6年分").get_attribute("aria-pressed")=="true"
    page.fill("input:visible", "補正予算")
    page.locator("details:not(.coverage):not(.topic-sheet):not(.budget-history) summary").first.click()
    assert page.locator("details[open] a").count() > 0
    page.fill("input:visible","存在しない検索語0000")
    page.get_by_role("button", name="否決").click()
    page.get_by_text("該当する議案はありません。").wait_for(timeout=3000)
    page.set_viewport_size({"width": 360, "height": 780})
    for code in sys.argv[2:] or codes:
        ward = json.loads((Path(__file__).parent / str(code) / "ward.json").read_text())
        assert page.goto(f"{base}{code}/").status == 200
        assert page.locator("h1").inner_text() == "みらい議会＠" + ward["name"]
        page.wait_for_function("window.next?.router?.isReady")
        print(code, flush=True)
        assert page.locator("header a").last.evaluate("a=>a.href") == base+code[:2]+"/"
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),code
        assert page.locator(".years button").first.inner_text()=="直近6年分"
        assert page.locator(".years button").first.get_attribute("aria-pressed")=="true"
        end = page.evaluate("window.__NEXT_DATA__.props.pageProps.endYear")
        window = range(end-5,end+1)
        page.get_by_role("button", name="議案名検索").click()
        page.fill("input:visible","補正予算")
        assert "補正予算" in page.locator(".external").evaluate("a=>new URL(a.href).searchParams.get('q')")
        sources = {s["url"]:s["year"] for s in ward["sources"]}
        sample = next((b for b in ward.get("titleIndex",[])+ward["bills"] if sources[b["source"]] in window),None)
        if sample:
            page.fill("input:visible",sample["name"])
            assert page.locator(".name-hit").first.get_attribute("href") in sources
        page.get_by_role("button", name="最新順").click()
        if not ward["sources"]:
            assert "未収録" in page.locator(".notice").inner_text()
            continue
        latest = next((s["year"] for s in ward["sources"] if s["year"] in window),None)
        current = [b for b in ward["bills"] if b["year"] == latest]
        if current:
            page.wait_for_selector("details:not(.coverage):not(.topic-sheet):not(.budget-history) summary")
            assert current[0]["name"] in page.locator("details:not(.coverage):not(.topic-sheet):not(.budget-history) summary").first.inner_text()
        else:
            assert page.locator("details:not(.coverage):not(.topic-sheet):not(.budget-history)").count() == 0
        for label,status in [("審議中","introduced"),("提出予定","preparing")]:
            if not any(x["status"]==status for x in ward["bills"]):
                assert not page.get_by_role("button", name=label).count()
                continue
            page.get_by_role("button", name=label).click()
            assert page.locator("details:not(.coverage):not(.topic-sheet):not(.budget-history)").count()==min(20,sum(x["status"]==status for x in ward["bills"]))
        page.get_by_role("button", name="最新順").click()
        assert page.locator(".years button").first.get_attribute("aria-pressed")=="true"
        page.get_by_role("button", name="議会資料").click()
        assert page.locator(".record").evaluate_all("els=>els.map(el=>el.getAttribute('href'))") == [s["url"] for s in ward["sources"] if s["year"] in window],code
        for y in sorted({s["year"] for s in ward["sources"]}, reverse=True):
            page.locator(".years button").filter(has_text=str(y)).click()
            expected = [s["url"] for s in ward["sources"] if s["year"] == y]
            assert expected and page.locator(".record").evaluate_all("els=>els.map(el=>el.getAttribute('href'))") == expected, (code,y)
        page.get_by_role("button", name="最新順").click()
        assert page.locator(".years button").first.get_attribute("aria-pressed")=="true"
        if sum(b["year"] in window for b in ward["bills"])>40:
            page.get_by_role("button", name="議案一覧").click()
            page.get_by_role("button", name="年分").click()
            assert page.locator("details:not(.coverage):not(.topic-sheet):not(.budget-history)").count() == 20
            page.get_by_role("button",name="さらに表示").click()
            assert page.locator("details:not(.coverage):not(.topic-sheet):not(.budget-history)").count() == 40
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.locator("header a").last.click()
    page.wait_for_url(base+code[:2]+"/")
    page.get_by_text("← 都道府県一覧").click()
    page.wait_for_url(base)
    assert not errors, errors
    browser.close()
    print(base, "councils OK")
