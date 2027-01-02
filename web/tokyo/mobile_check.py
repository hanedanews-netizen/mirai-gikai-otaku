"""Measure actual exported markup with the exported stylesheet and no remote requests."""
import json
import re
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"


def main():
    codes = json.loads((ROOT / "councils.json").read_text())
    with sync_playwright() as api:
        browser = api.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 360, "height": 800})
        page.route("**/*", lambda route: route.abort())
        css = re.findall(r'href="/gikai/([^"]+\.css)"', (OUT / "index.html").read_text())
        assert css
        for sheet in dict.fromkeys(css):
            page.add_style_tag(content=(OUT / sheet).read_text())
        for code in ["", *sorted({c[:2] for c in codes}), *codes]:
            html = (OUT / code / "index.html").read_text()
            body = html.split("<body>", 1)[1].split('<script id="__NEXT_DATA__"', 1)[0]
            width = page.evaluate("""html => {
                document.body.innerHTML = html;
                const coverage = document.querySelector('.coverage');
                const initial = document.documentElement.scrollWidth;
                if (coverage) coverage.open = true;
                document.getElementById('insights').open = true;
                document.getElementById('topics').open = true;
                return Math.max(initial, document.documentElement.scrollWidth);
            }""", body)
            if width > 360:
                raise ValueError(f"{code} mobile overflow {width}px")
        browser.close()
    print("Mobile layout verified", len(codes))


if __name__ == "__main__":
    main()
