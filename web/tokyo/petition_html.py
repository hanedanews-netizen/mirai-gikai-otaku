"""Static, script-independent archives. Never include meeting prose."""
import html,json,hashlib
from pathlib import Path
from collections import defaultdict,Counter
from urllib.parse import unquote
def e(v):return html.escape(str(v or '記載なし'))
notice='「請願DBは基本情報のみ」は、公開索引に発言データが登録されていない状態です。議会での審議の有無は判断できません。会議録は請願DBが自動収集・整理しているため、一部の記録に抜けや誤りがある場合があります。随時追加・修正されています。最新の内容はリンク先でご確認ください。'
def card(r):
 c,org,y,k,num,title,date,decision,committee,result,status,fields,summary,db,src,original,minutes,reason=r
 label={'一括審査':'一括審査の記録を確認','発言確認':'会議録を確認'}.get(minutes,'詳細を見る')
 ident='case-'+hashlib.sha256(db.encode()).hexdigest()[:24]
 desc=f'<p>みらい議会の説明（件名から自動生成）　{e(summary)}</p>' if summary else ''
 link=f'　<a href="{e(original)}" target="_blank" rel="noopener noreferrer">原文 ↗</a>' if original else ''
 return f"""<details id="{ident}" class="case" data-kind="{e(k)}" data-status="{e(status)}" data-topic="{e('|'.join(fields))}" data-record="{minutes}">
<summary><small>{e(k)}　{e(reason)}　{e(result if status!='結果記載なし' else status)}</small><b>{e(title)}</b></summary>
<p>受付番号 {e(num)}　受付日 {e(date)}　議決日 {e(decision)}　審査委員会 {e(committee)}　審査結果 {e(result if status!='結果記載なし' else status)}</p>
<p>生活分野（自動分類）　{e(' ／ '.join(fields))}</p>{desc}
<p><a href="{e(db)}" target="_blank" rel="noopener noreferrer">請願DBで{label} ↗</a>　<a href="{e(src)}" target="_blank" rel="noopener noreferrer">議会の出典 ↗</a>{link}</p></details>"""
def generate(rows):
 groups=defaultdict(lambda:defaultdict(list))
 for r in rows:groups[r[0]][int(r[2])].append(r)
 for code,g in groups.items():
  root=Path('public/petitions')/code
  root.mkdir(parents=True,exist_ok=True)
  years=sorted(g,reverse=True)
  name=e(g[years[0]][0][1])+'議会'
  path='/gikai/petitions/'+code+'/'
  def page(title,body,suffix='',revision=''):
   return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="revision" content="{revision}"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}｜みらい議会</title>
<link rel="canonical" href="https://hanedanews.com{path}{suffix}"><link rel="stylesheet" href="../archive.css"></head>
<body><main><nav><a href="/gikai/">みらい議会</a>　/　<a href="/gikai/{code}/#petitions">{name}</a>　/　<a href="{path}">全期間</a></nav>
<h1>{title}</h1><p>基本情報の提供元　<a href="https://seigandb.github.io/">請願DB</a>　採択は行政による実施を意味しません。</p>
<p>{notice}</p>{body}<footer>羽田ゆきまさ個人がチームみらい版を参考に作成した独自のサイトです。チームみらいが制作・運営する公式サイトではありません。今後の機能追加により仕様が変わる場合があります。<a href="/gikai/#about">このサイトについて</a></footer></main></body></html>"""
  index={}
  for y in years:
   cards=[card(r) for r in g[y]]
   payload=json.dumps(g[y],ensure_ascii=False,separators=(',',':')).encode()
   (root/f'{y}.json').write_bytes(payload)
   index[y]={'count':len(cards),'sha256':hashlib.sha256(payload).hexdigest()}
   (root/f'{y}.html').write_text(page(f'{name}　{y}年の請願・陳情等（{len(cards)}件）',''.join(cards)+'<script src="../archive.js" defer></script>',f'{y}.html',index[y]['sha256']))
  (root/'index.json').write_text(json.dumps(index))
  allrows=sum(g.values(),[])
  counts=Counter(r[3] for r in allrows)
  body=f'<p>{years[-1]}〜{years[0]}年のうち{len(years)}年分　全{len(allrows)}件　'+'　'.join(f'{k} {counts[k]}件' for k in ['請願','陳情','要望書'])+'</p><p>表示のない年は収録状況が不明です。年別の固定ページはJavaScriptなしでも読めます。</p>'
  totals=Counter(r[17] for r in allrows)
  body+='<p>会議録の照合状況　'+' ／ '.join(f'{e(k)} {v}件' for k,v in sorted(totals.items()))+'</p>'
  body+='<form hidden><input type="search" aria-label="全期間の検索" placeholder="全期間から件名・番号を検索">'
  for key,label,i in [('kind','区分',3),('topic','生活分野',11),('status','審査結果',10),('record','会議録',16)]:
   values=sorted({v for r in allrows for v in (r[i] if i==11 else [r[i]])})
   body+=f'<select name="{key}" aria-label="{label}"><option value="">{label}すべて</option>'+''.join(f'<option>{e(v)}</option>' for v in values)+'</select>'
  body+='''<button type="reset">解除</button><button type="button" id="expand">全期間を開く</button><button type="button" id="close">すべて閉じる</button></form><p role="status"></p>'''
  body+='<nav id="jump">'+''.join(f'<a href="{y}.html" data-y="{y}">{y}年（{len(g[y])}件）</a>' for y in years)+'</nav>'
  for y in years:
   body+=f'<details class="year" id="y{y}" data-rev="{index[y]["sha256"]}" {"open" if y==years[0] else ""}><summary>{y}年　{len(g[y])}件</summary><a href="{y}.html">{y}年の固定ページ →</a><div>'+(''.join(map(card,g[y])) if y==years[0] else '')+'</div></details>'
  (root/'index.html').write_text(page(name+'　住民の声・請願と陳情',body+'<script src="../archive.js" defer></script>'))
 print('Archive',len(groups),sum(map(len,groups.values())),len(rows),Counter(r[16]for r in rows))
