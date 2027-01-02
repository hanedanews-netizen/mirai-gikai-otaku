"""Build complete annual council expenditure tables from MIC e-Stat open Excel files."""
import datetime as dt
import hashlib, io, json, os, re, time, unicodedata, zipfile
from pathlib import Path
from urllib.parse import urljoin
import openpyxl
import requests
from bs4 import BeautifulSoup

BASE = 'https://www.e-stat.go.jp'
PREFIX = BASE+'/stat-search/file-download?statInfId='
ROOT = Path(__file__).resolve().parent


def norm(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(value)))


def ensure(condition, subject):
    if not condition:
        raise ValueError(subject)


JST=dt.timezone(dt.timedelta(hours=9))


def checked_code(code):
    digit=(11-sum(int(x)*(6-i) for i,x in enumerate(code))%11)%10
    return code+str(digit)


def city_name(name):
    return norm(name).translate(str.maketrans("ヶ檮惠", "ケ梼恵"))


def money(value):
    ensure(isinstance(value, (int, str)) and str(value).isdigit(), "invalid amount")
    return int(value)


def read_book(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        ensure(sum(x.file_size for x in z.infolist()) < 500_000_000, "large Excel document")
    return openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True, keep_links=False)


def extract(data, pref, year, table, expected):
    """Council expense = purpose column 001, total nature row 25/32, not row 01 personnel."""
    w=read_book(data)
    try:
        records=w.active.iter_rows(max_col=14, values_only=True)
        h=[norm(x) for x in next(records)]
        col={x:h.index(x) for x in ('決算年度','団体コード','団体名','表番号','行番号','業務コード')}
        field='001:議会費' if table==7 else '002:歳出総額'
        idx=h.index(field) if field in h else h.index('列'+field[:3])
        result={}
        line=(32 if pref else 25) if table==7 else 1
        for n,row in enumerate(records,2):
            if not str(row[col['行番号']]).isdigit() or int(row[col['行番号']])!=line:continue
            code=str(row[col['団体コード']]).zfill(6)
            if code[:5] not in expected:continue
            ensure(code == checked_code(code[:5]), 'invalid check digit')
            ensure(code.isdigit() and len(code)==6 and int(row[col['決算年度']])==year and int(row[col['表番号']])==table and int(row[col['業務コード']])==(62 if pref else 61), 'year/table mismatch')
            if '行名称' in h and table==7:
                ensure(norm(row[h.index('行名称')])=='歳出合計','unrecognized row')
            ensure(code not in result,'duplicate council')
            result[code]=(money(row[idx]),row[col['団体名']],openpyxl.utils.get_column_letter(idx+1)+str(n))
        ensure(len(result)==len(expected) and {k[:5] for k in result}==expected, ('coverage',table,year,len(result),len(expected)))
        return w.active.title, result
    finally:w.close()


def population(data,pref,year,expected):
    w=read_book(data)
    try:
        rows=w.active.iter_rows(max_col=6,values_only=True)
        h=[next(rows) for _ in range(6)]
        ix=4 if pref else 5
        ensure('住民基本台帳人口' in norm(h[0][0]) and '総計' in norm(h[0][0]) and f'令和{year+1-2018}年1月1日' in norm(h[0][0]),'population date')
        ensure(norm(h[3][ix])=='人口' and norm(h[4][ix])=='計' and norm(h[5][0])=='団体コード','population heading')
        result={}
        for n,r in enumerate(rows,7):
            code=str(r[0]).zfill(6)
            if code[:5] not in expected:continue
            ensure(code == checked_code(code[:5]), 'invalid check digit')
            # 総計 includes residents whose sex is not reported.
            ensure(code not in result and money(r[ix-1])+money(r[ix-2])<=money(r[ix]),'population check')
            result[code]=(money(r[ix]),r[ix-3],openpyxl.utils.get_column_letter(ix+1)+str(n))
        ensure(len(result)==len(expected),'missing population')
        return w.active.title, result
    finally:w.close()


def verify_form(data,pref,year):
    """A new nominal schema is accepted only with correct headings in the MIC form."""
    workbook=read_book(data)
    try:
        for name,limit in [('07',65),('02',16)]:
            body=list(workbook[name].iter_rows(max_row=limit,max_col=40,values_only=True))
            heading=[''.join(norm(x) for x in r if x is not None) for r in body]
            ensure(any('単位:千円' in t for t in heading),'unit not verified')
            ensure(any(f'令和{year-2018}年度' in t for t in heading),'wrong financial year in form')
            if name=='07':
                ensure(any('議会費' in norm(row[26]) for row in body[:12]),'expense heading')
                ensure(any(norm(row[26])=='(1)' for row in body[:12]),'expense column')
                line=32 if pref else 25
                ensure(any(''.join(norm(x) for x in r[:24] if x is not None)=='歳出合計' and
                    str(r[24])+str(r[25])==str(line) for r in body),'expense sum row')
            else:
                ensure(any(norm(row[14])=='歳出総額' for row in body) and
                       any(norm(row[14])=='(2)' for row in body),'total expense heading')
                ensure(any(f'令和{year-2018}年度'==norm(r[1]) and
                           str(r[11])+str(r[12])=='01' for r in body),'total expense row')
    finally:workbook.close()


def listings(year,pref=None):
    if pref is None:
        return BASE+f'/stat-search/files?page=1&layout=dataset&toukei=00200241&year={year+1}0'
    code='000001078091' if pref else '000001077756'
    return BASE+f'/stat-search/files?page=1&layout=dataset&toukei=00200251&tstat=000001077755&cycle=7&year={year+1}0&tclass1={code}&stat_infid=&result_page=1'


def locations(content):
    soup=BeautifulSoup(content,'html.parser')
    results={}
    for entry in soup.select('article'):
        label=norm(''.join(t.get_text() for t in entry.select('.stat-separator')))
        link=entry.select_one('a[href*="file-download"]')
        if not link or not label:continue
        url=urljoin(BASE,link['href'])
        if re.fullmatch(re.escape(PREFIX)+r'\d{12}&fileKind=0',url):
            results.setdefault(label,set()).add(url)
    return results


def one(links,pattern):
    found={u for label,urls in links.items() if re.fullmatch(pattern,label) for u in urls}
    if len(found)!=1:raise ValueError('missing or ambiguous official dataset: '+pattern)
    return found.pop()


def download(url):
    ensure(url.startswith(BASE+'/stat-search/'),'unapproved host')
    time.sleep(1.5)
    with requests.get(url,headers={'User-Agent':'HanedaNews-CouncilIndex/1.0 (+https://hanedanews.com/)'},stream=True,
                      timeout=(10,45),allow_redirects=False) as response:
        ensure(response.status_code==200,'e-Stat HTTP '+str(response.status_code))
        body=bytearray()
        for part in response.iter_content(65536):
            body.extend(part)
            ensure(len(body)<24_000_000,'file too large')
        return bytes(body)


def digest(body):
    return hashlib.sha256(body).hexdigest()


def write(path,body):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary=path.with_suffix('.tmp')
    temporary.write_bytes(body)
    os.replace(temporary,path)


def encode(doc):
    return (json.dumps(doc,ensure_ascii=False,separators=(',',':'))+'\n').encode()


def retrieve(url,raw,offline):
    if raw:
        f=raw/digest(url.encode())
        receipt=f.with_suffix('.json')
        if offline:
            data=f.read_bytes()
            meta=json.loads(receipt.read_bytes())
            ensure(meta['url']==url and meta['sha256']==digest(data),'raw receipt mismatch')
            return data,meta
    body=download(url)
    meta=dict(url=url,retrievedAt=dt.datetime.now(JST).isoformat(timespec='seconds'),sha256=digest(body))
    if raw:
        write(f,body)
        write(receipt,encode(meta))
    return body,meta


def collect(year,registry,fetch):
    """The survey year is the accounting year plus one. Always use the January population total."""
    sources={}
    finance={c:{} for c in registry}
    for fy in (year,year-1):
        pop_index=listings(fy)
        pop_html,pop_info=fetch(pop_index)
        pop_links=locations(pop_html)
        for pref in (False,True):
            scope='都道府県' if pref else '市区町村'
            expected={c for c in registry if c.endswith('000')==pref}
            index=listings(fy,pref)
            html,info=fetch(index)
            links=locations(html)
            items=[
                ('form',r'-調査表様式\(0[01]表[~〜]2[12]表\)','調査表様式'),
                ('fee',r'0?7歳出内訳及び財源内訳\(その1\)'+('' if pref else '_2'),'07 歳出内訳及び財源内訳（その１）'),
                ('total',r'0?2決算収支の状況','02 決算収支の状況'),
                ('population',r'\d{2}-0[13]【総計】'+scope+'別人口、人口動態及び世帯数','住民基本台帳人口（総計）'),
            ]
            for key,pattern,table in items:
                pop=key=='population'
                listing=pop_info if pop else info
                url=one(pop_links if pop else links,pattern)
                uid=url[len(PREFIX):][:12]
                ensure(uid not in sources,'repeated source')
                body,meta=fetch(url)
                meta=dict(meta,index=listing['url'],indexRetrievedAt=listing['retrievedAt'],
                    indexSha256=listing['sha256'],year=fy,scope=scope,table=table,field=key,
                    unit='人' if pop else '千円')
                sources[uid]=meta
                if key=='form':
                    verify_form(body,pref,fy)
                    meta['sheet']='02,07'
                    continue
                if pop:
                    sheet,records=population(body,pref,fy,expected)
                else:
                    sheet,records=extract(body,pref,fy,7 if key=='fee' else 2,expected)
                meta.update(sheet=sheet,rows=len(records))
                for code,(value,name,cell) in records.items():
                    c=code[:5]
                    expected_name=city_name(registry[c]['name'])
                    ensure(city_name(name).endswith(expected_name) if pop else city_name(name)==expected_name,
                           'unexpected name '+c)
                    row=finance[c].setdefault(str(fy),{})
                    row.update({key:value,key+'Source':uid,key+'Cell':cell})
    doc=dict(years=[str(year-1),str(year)],finance=finance,sources=sources,
             sha256=digest(encode([finance,sources])))
    validate(doc,registry)
    return doc


def validate(doc,registry):
    years=doc['years']
    year=int(years[-1])
    ensure(years==[str(year-1),str(year)] and 2025<=year<dt.datetime.now(JST).year,'invalid fiscal year')
    rows=doc['finance']
    sources=doc['sources']
    ensure(len(rows)==1788 and rows.keys()==registry.keys(),'invalid national registry')
    ensure(doc['sha256']==digest(encode([rows,sources])),'annual checksum mismatch')
    ensure(len(sources)==16,'source count')
    seen=set()
    for uid,src in sources.items():
        ensure(re.fullmatch(r'\d{12}',uid) and src['url']==PREFIX+uid+'&fileKind=0','invalid source')
        field=src['field']
        scope=src['scope']
        pref=scope=='都道府県'
        pop=field=='population'
        ensure(scope in ('市区町村','都道府県') and field in ('fee','total','population','form') and
               str(src['year']) in years and src['unit']==('人' if pop else '千円'),'wrong source type')
        ensure(src['index']==listings(src['year'],None if pop else pref),'wrong index')
        ensure(src['sheet'] and (field=='form' or src['rows']==(47 if pref else 1741)),'incomplete source')
        for timestamp in ['retrievedAt','indexRetrievedAt']:
            ensure(dt.datetime.fromisoformat(src[timestamp]).utcoffset()==dt.timedelta(hours=9),'invalid timestamp')
        for key in ['sha256','indexSha256']:
            ensure(re.fullmatch('[0-9a-f]{64}',src[key]),'invalid hash')
        seen.add((scope,field,src['year']))
    ensure(len(seen)==16,'missing table')
    cells=set()
    for c,years_data in rows.items():
        ensure(set(years_data)==set(years),'missing annual values '+c)
        pref=c.endswith('000')
        scope='都道府県' if pref else '市区町村'
        for fy,row in years_data.items():
            for key in ('fee','total','population'):
                ensure(type(row[key]) is int and row[key]>0,'invalid amount '+c)
                uid=row[key+'Source']
                src=sources[uid]
                ensure(src['field']==key and str(src['year'])==fy and src['scope']==scope,'incorrect reference '+c)
                cell=row[key+'Cell']
                ensure(re.fullmatch('[A-Z]{1,3}[1-9][0-9]{0,6}',cell) and (uid,cell) not in cells,'invalid or repeated cell')
                cells.add((uid,cell))
                if fy in registry[c] and registry[c][fy][key] is not None:
                    ensure(registry[c][fy][key]==row[key],'MIC handoff discrepancy '+c)
            ensure(row['fee']<=row['total'],'expense exceeds total '+c)
            if pref:
                ensure(row['population']==sum(year_rows[fy]['population'] for k,year_rows in rows.items()
                     if k.startswith(c[:2]) and k!=c),'population mismatch '+c)
    return year


def refresh(prior,latest,registry):
    old=validate(prior,registry)
    new=validate(latest,registry)
    ensure(old<=new<=old+1,'cannot skip a fiscal year')
    for fy in set(prior['years']) & set(latest['years']):
        for c in registry:
            for key in ('fee','total','population'):
                ensure(prior['finance'][c][fy][key]==latest['finance'][c][fy][key],
                       'changed previously verified value '+fy+' '+c)
    if old==new and {k:v['sha256'] for k,v in prior['sources'].items()}=={k:v['sha256'] for k,v in latest['sources'].items()}:
        return prior
    return latest


def main():
    from argparse import ArgumentParser
    ap=ArgumentParser()
    ap.add_argument('--update',action='store_true',help='Check on the first and fifteenth of each month')
    ap.add_argument('--force',action='store_true',help='Check for updates immediately')
    ap.add_argument('--raw-dir',type=Path,help='Save original documents and receipts outside the repository')
    ap.add_argument('--offline',action='store_true',help='Rebuild from existing receipts and verify contents')
    args=ap.parse_args()
    registry=json.loads((ROOT/'finance.json').read_bytes())
    path=ROOT/'annual.json'
    doc=json.loads(path.read_bytes())
    current=validate(doc,registry)
    today=dt.datetime.now(JST).date()
    print('総務省決算統計',doc['years'],len(doc['finance']),'団体 検証済み')
    if args.offline:
        ensure(args.raw_dir,'--raw-dir required')
        rebuilt=collect(current,registry,lambda url:retrieve(url,args.raw_dir,True))
        ensure(doc==rebuilt,'rebuild differs from published version')
        print('原本から再集計し全件一致')
    elif args.force or (args.update and today.day in (1,15) and today.year-1>current):
        try:
            latest=collect(min(current+1,today.year-1),registry,lambda url:retrieve(url,args.raw_dir,False))
            combined=refresh(doc,latest,registry)
            if combined is not doc:
                write(path,encode(combined))
                print('議会費を更新',combined['years'])
        except Exception as exc:
            if args.force:raise
            print('::warning::議会費は検証済みの前回値を保持',current,type(exc).__name__,str(exc)[:120])


if __name__=='__main__':main()
