import json,sys,shutil,re
from pathlib import Path
from collections import Counter
from playwright.sync_api import sync_playwright
from petitions import validate

rows=validate(json.loads(Path('out/petitions.json').read_bytes()))['rows']
counts=Counter(r[0] for r in rows)
for code in json.loads(Path('councils.json').read_bytes()):
 page=(Path('out')/code/'index.html').read_text()
 assert 'id="petitions"' in page
 preview=json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',page)[1])['props']['pageProps']['preview']
 assert preview['count']==counts[code] and preview['latest']==[r for r in rows if r[0]==code][:5]
print(len(counts),len(rows),Counter(r[10] for r in rows),flush=True)
if len(sys.argv)>1:
 with sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=shutil.which('google-chrome') or shutil.which('chromium'))
  for width in (360,1280):
   p=b.new_page(viewport={'width':width,'height':800})
   for code in ['']+[c+'/' for c in ('13111','13109','13104') if c in counts]:
    p.goto(sys.argv[1]+code+'#petitions',wait_until='domcontentloaded')
    v=p.locator('#petitions')
    if code:p.wait_for_function('window.next?.router?.isReady');v.locator('button[aria-expanded=false]').first.click()
    v.locator('article').first.wait_for()
    expected=counts[code[:5]] if code else len(rows)
    assert str(expected) in v.locator('[role=status]').inner_text()
    assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
    v.locator('input').fill('zzzzzzz')
    assert v.locator('article').count()==0
    v.locator('input').fill('')
    if not code:
     v.locator('[aria-label="請願の審査結果"]').select_option(label='趣旨採択')
     assert v.locator('article').first.locator('strong').inner_text()=='趣旨採択'
   p.close()
  b.close()
 print('desktop + mobile ok')
