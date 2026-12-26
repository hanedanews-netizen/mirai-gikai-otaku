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
    codes = json.loads((Path(__file__).parent / "councils.json").read_text())
    assert page.locator(".grid a").count() == len(codes) == 62
    for label,count in [("島しょ",9),("多摩の町村",4),("多摩の市",26),("23区",23),("すべて",62)]:
        page.get_by_role("button",name=label).click()
        assert page.locator(".grid a").count() == count
    for code in codes:
        ward = json.loads((Path(__file__).parent / str(code) / "ward.json").read_text())
        link = page.locator(".grid a").filter(has_text=ward["name"])
        assert link.evaluate("a => a.href") == f"{base}{code}/"
    page.fill("input", "１３１１１")
    page.locator(".grid a").click()
    page.wait_for_url(base + "13111/")
    page.wait_for_selector(".years")
    page.get_by_role("button",name="年分").click()
    page.fill("input", "補正予算")
    page.locator("summary").first.click()
    assert page.locator("details[open] a").count() > 0
    page.fill("input","存在しない検索語0000")
    page.get_by_role("button", name="否決").click()
    page.get_by_text("該当する議案はありません。").wait_for(timeout=3000)
    page.set_viewport_size({"width": 360, "height": 780})
    for code in codes:
        ward = json.loads((Path(__file__).parent / str(code) / "ward.json").read_text())
        assert page.goto(f"{base}{code}/").status == 200
        assert page.locator("h1").inner_text() == "みらい議会＠" + ward["name"]
        page.wait_for_function("window.next?.router?.isReady")
        print(code, flush=True)
        latest = ward["sources"][0]["year"] if ward["sources"] else None
        current = [b for b in ward["bills"] if b["year"] == latest]
        if current:
            page.wait_for_selector("summary")
            assert current[0]["name"] in page.locator("summary").first.inner_text()
        else:
            assert page.locator("details").count() == 0
        for label,status in [("審議中","introduced"),("提出予定","preparing")]:
            page.get_by_role("button", name=label).click()
            assert page.locator("details").count()==min(20,sum(x["status"]==status for x in ward["bills"]))
        page.get_by_role("button", name="最新順").click()
        page.get_by_role("button", name="議会資料").click()
        for y in sorted({s["year"] for s in ward["sources"]}, reverse=True):
            page.locator(".years button").filter(has_text=str(y)).click()
            expected = [s["url"] for s in ward["sources"] if s["year"] == y]
            assert expected and page.locator(".record").evaluate_all("els=>els.map(el=>el.getAttribute('href'))") == expected, (code,y)
        if len(ward["bills"])>40:
            page.get_by_role("button", name="議案一覧").click()
            page.get_by_role("button", name="年分").click()
            assert page.locator("details").count() == 20
            page.get_by_role("button",name="さらに表示").click()
            assert page.locator("details").count() == 40
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.get_by_text("← 自治体一覧").click()
    page.wait_for_url(base)
    assert not errors, errors
    browser.close()
    print(base, "62 councils OK")
