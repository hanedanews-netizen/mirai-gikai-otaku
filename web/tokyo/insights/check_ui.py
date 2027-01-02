"""Smoke-test the four insights on the local export or the published site."""
import argparse
from pathlib import Path
import shutil
from urllib.parse import unquote
from playwright.sync_api import sync_playwright

def check(live):
    base = "https://hanedanews.com/gikai/" if live else "http://localhost/gikai/"
    root = Path(__file__).resolve().parents[1] / "out"
    with sync_playwright() as api:
        browser = api.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 360, "height": 810}, locale="ja-JP")
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        failed_once = False
        if not live:
            def local(route):
                nonlocal failed_once
                url = route.request.url.split("?")[0]
                if not url.startswith(base):
                    return route.abort()
                file = (root / unquote(url[len(base):])).resolve()
                if file.is_dir():
                    file = (file / "index.html").resolve()
                if not file.is_relative_to(root) or not file.is_file():
                    return route.abort()
                if file == root / "insights.json" and not failed_once:
                    failed_once = True
                    return route.fulfill(status=503, body="")
                route.fulfill(path=file)
            page.route("**/*", local)

        def visit(route):
            same_page = page.url.split("#")[0] == (base + route).split("#")[0]
            response = page.goto(base + route, wait_until="domcontentloaded")
            if response is None:
                assert same_page and page.url.endswith("#" + route.split("#")[-1]), route
            else:
                assert response.ok, route
            page.wait_for_function("window.next?.router?.isReady")

        def fits():
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url
            assert not errors, errors

        visit("#insights")
        if not live:
            page.locator("#insights [role=alert] button").click()
        page.locator(".compare-row").first.wait_for()
        for code in ("13111", "13107", "07564", "20207"):
            page.locator(".stat-fields input").fill(code)
            page.locator(f'[data-match="{code}"] button').click()
        assert page.locator(".chosen .compare-row").count() == 4
        page.locator(".stat-fields input").fill("13000")
        assert page.locator('[data-match="13000"] button').is_disabled()
        page.locator(".stat-switch button").last.click()
        page.locator(".chosen").filter(has_text="個別推計なし").wait_for()
        fits()
        visit("13/#insights")
        page.locator(".stat-fields input").fill("13111")
        page.locator('[data-match="13111"] a').click()
        page.locator("#insights[open] .fund-grid").wait_for()
        assert page.locator("#insights [data-series]").count() == 3
        fits()
        visit("13111/#coverage")
        page.locator("#coverage[open]").wait_for()
        assert page.locator("#coverage li").count() == 6
        fits()
        visit("#search=1&q=給食&type=予算")
        page.locator(".name-hit .bill-type").first.wait_for()
        assert set(page.locator(".name-hit .bill-type").all_text_contents()) == {"予算"}
        assert page.locator(".scope-line").get_attribute("data-size") == "1788"
        fits()
        visit("13111/#view=names&type=条例")
        page.wait_for_function("document.querySelector('select[aria-label=議案の種類]')?.value==='条例'")
        page.locator(".name-hit .bill-type").first.wait_for()
        assert set(page.locator(".name-hit .bill-type").all_text_contents()) == {"条例"}
        fits()
        browser.close()
        print("Insights verified", base, "retry tested" if failed_once else "live")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    check(parser.parse_args().live)
