"""Build only the permitted public projection of Seigan DB. No background scheduler."""
import concurrent.futures, datetime, hashlib, json, re, sys, time, unicodedata
from pathlib import Path
from urllib.parse import urlsplit,quote
from urllib.request import urlopen

base='https://seigandb.github.io/'
out=Path('public/petitions.json')
def digest(b):return hashlib.sha256(b).hexdigest()
def encode(o):return json.dumps(o,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()
def require(ok):
 if not ok:raise ValueError('invalid petition snapshot')
def fetch(path):
 require(re.fullmatch('data/[a-zA-Z0-9_/-]+[.]json',path))
 for attempt in range(3):
  try:
   with urlopen(base+path,timeout=20) as r:
    require(r.url.startswith(base))
    return r.read()
  except OSError:
   if attempt==2:raise
   time.sleep(3+attempt*5)
topics={'教育・子育て':'学校|教育|子育|給食|保育|幼稚|児童|子ども|こども|学童|学級|学費|教員|生徒|教科書','医療・福祉':'医療|病院|医師|介護|高齢|障害|障がい|福祉|保健|ワクチン|接種|年金|健康|感染|生活保護|診療|手当','交通・まちづくり':'交通|道路|駅|鉄道|バス|再開発|住宅|建築|駐車|歩道|公園|自転車|施設|都市計画(?!税)','税・仕事・家計':'税|賃金|雇用|労働|物価|所得|負担|料金|使用料|事業者|消費者|インボイス|補助金','防災・安全':'防災|災害|地震|避難|消防|防犯|安全|事故|犯罪','環境・動物':'環境|気候|ごみ|ゴミ|廃棄|緑地|樹木|動物|犬|猫|原発|温暖|水質|騒音','人権・平和':'人権|平和|差別|戦争|核兵器|基地|夫婦|同性|ジェンダー|憲法|軍事|停戦','行政・議会':'議会|議員|議事|行政|選挙|職員|情報公開|自治体|条例|区政|市政|政治'}
def summary(t):
 s=re.sub(r'(に関する|についての?|の)?(請願|陳情|要望)(書)?[。 ]?$','',t.strip())
 if re.fullmatch('区立小中学校の給食費の無償化(を求める)?',s):return '区立の小学校と中学校で、家庭が払う給食費を無料にしてほしいという要望です。'
 if s=='固定資産税及び都市計画税の軽減措置の継続について意見書の提出':return '固定資産税と都市計画税の負担を軽くする制度を続けるよう、議会に意見書の提出を求めています。'
 if '意見書' in s and re.search('提出|採択|可決',s) and not re.search('反対|しない|撤回|中止|見送',s):
  m=re.fullmatch(r'「?(.+?)(?:を求める|に関する|について)意見書(?:[」】]|\(案\))*[をの]?(?:提出|採択).*',s)
  if m:return '「'+m[1].strip('「」')+'」について、議会に意見書の'+('提出' if '提出'in s else '採択')+'を求めています。'
 if s.endswith('を求める'):return s[:-len('を求める')]+'を求めています。'
 return '件名の要点　'+s
def url(u):
 if not u:return ''
 p=urlsplit(u)
 return u if p.scheme=='https' and p.hostname and not p.username else ''
def row(x):
 t=x['title'];r=unicodedata.normalize('NFKC',re.sub(r'\s','',x['result'].replace(chr(8203),'')))
 k='採択' if re.fullmatch(r'(?:\d+月\d+日)?採択(?:送付\(.+\))?',r)else '不採択' if re.fullmatch(r'(?:\d+月\d+日)?不採択',r)else '継続審査' if r in ('継続','継続審査')else '結果記載なし' if r in ('','-','―')else 'その他の記載'
 return [x['code'],x['org'],x['year'],x['kind'],x['number'],t,x.get('date',''),x.get('decision',''),x.get('committee',''),x['result'],k,[a for a,b in topics.items()if re.search(b,t)]or['その他'],summary(t),base+'#case?id='+quote(x['id'],safe=''),url(x['source']),url(x.get('original'))]

def safe(s):
 if not s:return ''
 p=urlsplit(s)
 require(p.scheme=='https' and p.hostname and p.hostname.endswith(('.jp','.gijiroku.com')) and not p.username and not p.password and not p.port and not re.search(r'[\\\x00-\x1f]',s))
 return s

# Reviewed public titles (officials, infrastructure, generic phrases), never applicant fields.
REVIEWED={
 "13c0ffe73daccf536084cd37e323484641e2e439c0fd436c8296cfe703f02fae",
 "2d855aade036d6089faad3acb4b4597f2cc978be3ce3856f0fc853f364126208",
 "3291a4e443d1b0f840d5eff6df0da038cc6205b28d6067ae74c8266d4968bb37",
 "3cba107d519d665c69ee8acc91aa6a58f947336160c7d07a7e5049514d21e01a",
 "3cebc22830daea47ee604580103bb21007aec7c5835dcb3cb02b2b5cf2685f45",
 "420dce8b14bdd1881d403ef28b9d90f9358727b37200f44c61b0d7134d2e5b9c",
 "4db163ee68ecf9b84ed165c07bd317de16ce5c212cef2970c94e26599394943e",
 "50f4c6bcce36ef3d7e26e94e26f56346afe0405e987005eec8a07d878875ff32",
 "5224cfd670a8bca3e2ee0d57e4ac938e8d4692915fa0f9b10148541452a1d31e",
 "542bdac8e6b05c3d60f5d1d2f63b7bf3b07bc650b019571e5fe009eca52f0662",
 "54cc33415796560bfcea7b7d83c9135b2467584f17fbda26bbe946239a64260a",
 "550c5456c1ec2bb263ba8bc8a102905f51130047bb790c7a3578e19f85d3c10b",
 "5547bfc21449a5086d449d8f18d10c98b63b21125cb537615a0a6953772b188e",
 "61af252ba1cda0b074f573c78f76db1a1acb2054cd8134fbc70f148a52d23698",
 "69777a43974f491380ed37a629fc0386d5d677f86f99f74afe8433605aad530c",
 "75eb5f369ac9903d20b9e0b53308d4a0f246743130d4fbb37feaa7fb3f21f82d",
 "8c60b9ebc2ceda9d40b95712eb84962d7fbb6c30977336a56ef5768b9f04bb59",
 "8cc9e0a6c46b40796306dd3f71e8623da9f4ab5d9bf3668f880a47052b4b440c",
 "95b14d8895f90bebbd441bb03efa582f1a1f1372ca1f3020ea314e5e78b4b651",
 "9f5e4b68d2bc8017f8c63a46f54653284b30acac0d1539a0d869c6749571677f",
 "a31391145d634fada46f1296e2024da8b068a6595d973aff0bd7aced9b78a329",
 "a7fe9d84146c3f60eda897cdd2b4b3feeb7fdce0867369ae40985f2ee5ea8386",
 "ac3d529ce437a52d20c5898e18c905ca879aa537245a8307f53c1858c6cea602",
 "ae5a420805b53c8f08a67d94ddb25cbe9dbe366f6471267ec99debe8e6215074",
 "b05d9f98cb5feb414483c3e908f0867cd35a72ce1108b93c798a9850da37f3a8",
 "b62a057441bc2308d500a8efa9e00fb7ad5735a3e8cdb96bf1eb060bde032dd9",
 "c0307a1ac0ca080521bfab36107489d5d2e2e7f1272687746a1b9b027b170bf3",
 "c297b0974be7acab044fc2734b8619256ae6eac5224b71b26b4ac46b3e4f719b",
 "c87b4b1e129493d4901a5fda8b41f054a9c7c8204bc87646afc11ffd8bf62719",
 "cb1aeed43ea64caeaafe545fded607d9a6153a0c1efeb0bc31199af696934feb",
 "e0d2f38db4940af80438800ca0dffa8a0cfd4106290f6edf599391ce70cae701",
 "f3c2d01b12584f08dde00dc2ec938b8e1dfa6a95edafea53d11144bda1148303",
 "f89e8e513132557dd60ed958e432c8a85a3e5cdda248628d223d1cf1ae2eb276",
}
def project(x):
 v=row(x)
 v[4]=x.get('official_number') or x['number']
 v[14:16]=[safe(x['source']),safe(x.get('original'))]
 require(v[14] and v[5] and x['id'])
 if digest(v[5].encode()) not in REVIEWED and re.search(r'氏|様|さん|個人名|番地|@|\d{2,4}[-ー]\d{2,4}[-ー]\d{3,4}|[年月日]生まれ|申立人|請願者|陳情者',unicodedata.normalize('NFKC',v[5])):
  v[5]='件名は請願DBでご確認ください（個人情報への配慮）'
  v[11:13]=[['その他'],'']
 if v[12].startswith('件名の要点') or re.search('ない|撤回|反対|中止|除く|取り消',v[5]):v[12]=''
 r=unicodedata.normalize('NFKC',re.sub(r'\s','',v[9]))
 if r in ('趣旨採択','趣旨了承','審査終了','審議未了'):v[10]=r
 if re.fullmatch(r'不採択\((?:R?\d+[年.]\d+[月.]\d+日?)\)',r):v[10]='不採択'
 return v

def order(v):
 s=unicodedata.normalize('NFKC',re.sub(r'\s','',v[6] or ''))
 a=list(map(int,re.findall('[0-9]+',s)))
 if len(a)==2:a.insert(0,int(v[2]))
 if len(a)==3:
  if a[0]<100:a[0]+=1988 if '平成' in s else 2018
  try:return datetime.date(*a).isoformat()
  except ValueError:pass
 return str(v[2])+'-00-00'

def validate(data):
 rows=data['rows']
 require(rows and len(rows)==len(set(r[13] for r in rows)))
 require(digest(encode(rows))==data['hash'])
 for r in rows:
  require(len(r) in (16,17,18) and r[13].startswith(base+'#case?id=') and safe(r[14]) and r[5])
  safe(r[15])
 return data

def build(old,full=False):
 idx=json.loads(fetch('data/index.json'))
 require(idx['schema_version']==1)
 def get(path):
  b=fetch(path)
  require(digest(b)==idx['files'][path]['sha256'])
  return json.loads(b)
 lookup=get('data/case_index.json')
 org={o['id']:str(o['municipality_code']) for o in get('data/organizations.json')}
 version=digest(Path(__file__).read_bytes())
 previous={r[13]:r for r in old.get('rows',[])}
 groups={}
 for key,l in lookup.items():groups.setdefault(l['shard'],set()).add(base+'#case?id='+quote(key,safe=''))
 def one(s):
  path=s['path']
  code=org[s['organization_id']]
  require(re.fullmatch('[0-9]{5}',code) and Path(code,'ward.json').is_file())
  token=idx['files'][path]['sha256']+code
  ids=groups.get(path,set())
  if not full and old.get('version')==version and old['files'].get(path)==token and ids<=previous.keys():
   rows=[previous[i][:16] for i in ids]
  else:
   cases=get(path)['cases']
   require(all(x['year']==s['year'] for x in cases))
   rows=[project(dict(x,code=code)) for x in cases]
  require(len(rows)==s['count']==len(ids) and {r[13] for r in rows}==ids)
  return path,token,rows
 with concurrent.futures.ThreadPoolExecutor(5) as pool:parts=list(pool.map(one,idx['shards']))
 rows=sorted([r for _,_,rs in parts for r in rs],key=lambda r:(order(r),r[13]),reverse=True)
 require(len(rows)==idx['cases']==len(lookup))
 from petition_records import refresh
 from urllib.parse import unquote
 coverage=get('data/record_coverage.json')
 require(isinstance(coverage,dict))
 statuses=refresh(idx,lookup,fetch,full,coverage)
 for r in rows:
  r.extend(statuses[unquote(r[13].split('id=',1)[1])])
 return validate(dict(rows=rows,files={p:t for p,t,_ in parts},version=version,hash=digest(encode(rows))))

if __name__=='__main__':
 p=Path(sys.argv[1])
 old=validate(json.loads(p.read_bytes())) if p.is_file() else {}
 today=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()
 full='--full' in sys.argv or today.weekday()==6 or today.day==1
 try:data=build(old,full)
 except Exception as e:
  if not old or len(old["rows"][0])!=18:raise
  print('::warning::SeiganDB refresh failed, retaining verified snapshot',type(e).__name__)
  data=old
 print(datetime.datetime.now(datetime.timezone.utc),len(data['rows']),data['hash'])
 from petition_html import generate
 generate(data['rows'])
 out.with_suffix('.tmp').write_bytes(encode(data))
 out.with_suffix('.tmp').replace(out)
