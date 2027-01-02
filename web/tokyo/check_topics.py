"""Exercise the local export or the production site on a phone-sized viewport."""
import argparse
import json
from pathlib import Path
import shutil
from urllib.parse import unquote
from playwright.sync_api import sync_playwright


def check(live):
    base="https://hanedanews.com/gikai/" if live else "http://localhost/gikai/"
    registry=json.loads(Path("topics/evidence/cases.json").read_bytes())
    years=json.loads(Path("topics/finance/annual.json").read_bytes())["years"]
    with sync_playwright() as api:
        browser=api.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        page=browser.new_page(viewport={"width":360,"height":800},locale="ja-JP")
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        if not live:
            def serve(route):
                url=route.request.url.split("?")[0]
                if not url.startswith(base):
                    return route.abort()
                root=Path("out").resolve()
                file=(root/unquote(url[len(base):])).resolve()
                if file.is_dir():
                    file=file/"index.html"
                if not file.is_relative_to(root) or not file.is_file():
                    return route.abort()
                route.fulfill(path=file)
            page.route("**/*",serve)

        def visit(code):
            response=page.goto(base+(code+"/" if code else "")+"#topics",wait_until="domcontentloaded")
            assert response.ok,response.status
            page.wait_for_function('window.next?.router?.isReady && document.getElementById("topics")?.open')
            assert page.evaluate("document.documentElement.scrollWidth")<=360,code
        for area,prefix in [("","./"),("13","../")]:
            visit(area)
            if not area:
                assert "1,788" in page.locator("#topics").inner_text()
            page.locator("#topics input[type=search]").fill("大田区")
            assert page.locator("#topics .topic-row a").first.get_attribute("href")==prefix+"13111/#topics"
        for code in ("13107","03210","13205","13118","02000","03322","13111"):
            visit(code)
            amounts=page.locator("#topics .budget-pair").inner_text()
            assert all(y+"年度" in amounts for y in years) and "住民1人当たり" in amounts
            assert page.locator('#topics .budget-pair a[href^="https://www.e-stat.go.jp/"]').count()==8
            page.locator("#topics .budget-history summary").click()
            assert "2023年度" in page.locator(".budget-history").inner_text()
            decisions=page.locator("#topics .decision")
            expected=[r for r in registry if r["code"]==code]
            assert decisions.count()==len(expected)
            for i,row in enumerate(expected):
                item=decisions.nth(i)
                assert row["body"]+"・"+row["result"] in item.inner_text()
                assert item.locator("a").evaluate_all("links=>links.map(a=>a.href)")==[s["url"] for s in row["sources"]]
            print("Checked",code,len(expected))
        page.locator("#topics .topic-filters a").first.click()
        page.wait_for_function('location.hash.includes("view=names")')
        assert not errors,errors
        browser.close()
        print("Mobile comparison, decisions, search OK",base)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true")
    check(parser.parse_args().live)
