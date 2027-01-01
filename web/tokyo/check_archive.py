from collections import defaultdict
from pathlib import Path
import hashlib,json,sys,shutil
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

out=Path('out')
by=defaultdict(list)
for row in json.loads((out/'petitions.json').read_bytes())['rows']:
 by[row[0],row[2]].append(row)
for (code,year),rows in by.items():
 root=out/'petitions'/code
 b=(root/f'{year}.json').read_bytes()
 assert json.loads(b)==rows
 assert json.loads((root/'index.json').read_bytes())[str(year)]=={'count':len(rows),'sha256':hashlib.sha256(b).hexdigest()}
 doc=BeautifulSoup((root/f'{year}.html').read_bytes(),'html.parser')
 assert doc.select_one('meta[name=revision]')['content']==hashlib.sha256(b).hexdigest()
 assert len(doc.select('.case'))==len(rows)
 for item,r in zip(doc.select('.case'),rows):
  assert r[17] in item.summary.text
  assert item.b.text==r[5] and item.a['href']==r[13] and item['data-record']==r[16]
  assert ('一括審査' in item.a.text)==(r[16]=='一括審査')
 assert '/gikai/petitions/'+code+'/' in (out/code/'index.html').read_text()
print('archive static',len(by),sum(map(len,by.values())),flush=True)
if len(sys.argv)==1:sys.exit()
base=sys.argv[1]+'petitions/'
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=shutil.which('google-chrome') or shutil.which('chromium'))
 for code in sorted({c for c,y in by}):
  if 'all' not in sys.argv and code not in {'13108','13203','13206','13105'}:continue
  p=b.new_page(viewport={'width':375,'height':812})
  years=sorted([y for c,y in by if c==code],reverse=True)
  expected=[r for y in years for r in by[code,y]]
  p.goto(base+code+'/')
  assert p.locator('.case').count()==len(by[code,years[0]])
  ms=p.evaluate("performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd")
  p.click('#expand')
  p.wait_for_function("n=>document.querySelectorAll('.case').length===n",arg=len(expected))
  assert p.locator('.case b').all_text_contents()==[r[5] for r in expected]
  assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
  p.click('#close')
  p.click(f'[data-y="{years[-1]}"]')
  assert p.locator('.case:visible').count()==len(by[code,years[-1]])
  p.locator('.case:visible summary').first.click()
  p.reload()
  p.locator('.case[open]').first.wait_for()
  p.select_option('[name=record]',label='未確認' if any(r[16]=='未確認' for r in expected) else expected[0][16])
  p.wait_for_function("()=>document.querySelector('[role=status]').textContent.startsWith('該当')")
  chosen=p.locator("[name=record]").input_value()
  assert p.locator(".case:visible").count()==sum(r[16]==chosen for r in expected)
  print(code,len(expected),round(ms),flush=True)
  p.close()
 b.close()
