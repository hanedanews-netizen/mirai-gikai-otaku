import hashlib,json
def extract(id,b,sha):
 if hashlib.sha256(b).hexdigest()!=sha:raise ValueError('hash')
 d=json.loads(b)
 if d['case_id']!=id:raise ValueError('case')
 rows=[]
 for s in d['fields'].get('sessions',[]):
  has=any(isinstance(v,dict) and isinstance(v.get('text'),str) and v['text'].strip() for v in s.get('speeches',[]))
  key=[s.get(k)for k in ('meeting_id','date','source','joint_case_ids')]
  rows.append([has,s.get('shared_speech_case'),bool(s.get('joint')),key,str(s.get('committee')or '')[:70],s.get('speeches')==[]])
 return [sha,rows]
def resolve(raw,lookup):
 result={}
 for id,value in raw.items():
  if not value:result[id]=None;continue
  sha,rows=value;ok=[];shared=False;invalid=False
  for has,ref,joint,key,name,empty in rows:
   meet,date,source,ids=key
   if ref:
    target=raw.get(ref) if isinstance(ref,str) else None
    if not (joint and empty and all(key) and isinstance(ids,list) and 2<=len(ids)<=70 and all(isinstance(k,str) for k in ids) and len(set(ids))==len(ids) and all(raw.get(k)for k in ids) and ref in ids and id in ids and ref!=id and target and lookup[id]['detail']!=lookup[ref]['detail'] and sum(1 for h,r,j,k,*_ in target[1] if h and not r and j and k==key)==1):
     invalid=True;continue
    shared=True
   if has or ref:ok.append([str(date or '')[:16],name])

  result[id]=[sha,len(ok),*(ok[0]if ok else ['','']),shared,invalid]
 return result

BASIC = "請願DBは基本情報のみ"
FAILED = "みらい議会で取得失敗・再確認予定"
CONFLICT = "請願DBの索引を照合中"
JOINT = "一括審査の参照を確認中"
EMPTY = "発言データを確認中"

def diagnose(path, coverage, sha, value):
 if not path:
  if (coverage.get("level")=="basic" and coverage.get("sessions")==0
      and coverage.get("speeches")==0 and not coverage.get("events")
      and not coverage.get("draft") and not coverage.get("joint")):
   return BASIC
  return CONFLICT
 if not sha or coverage.get("revision")!=sha or coverage.get("level")!="minutes":
  return CONFLICT
 if not value:return FAILED
 if value[5]:return JOINT
 if not value[1]:return EMPTY
 return "一括審査" if value[4] else "発言確認"

def refresh(idx,lookup,fetch,full,coverage):
 from pathlib import Path
 from concurrent.futures import ThreadPoolExecutor
 import re
 cache=Path('.petition-cache.json')
 try:
  old=json.loads(cache.read_bytes())
  if not isinstance(old,dict):old={}
 except (OSError,ValueError):old={}
 def one(id):
  path=lookup[id].get('detail')
  if not path:return None
  try:
   if not re.fullmatch('data/minutes/[a-zA-Z0-9_-]+[.]json',path):raise ValueError()
   sha=idx['files'][path]['sha256']
   if not full and old.get(id) and old[id][0]==sha:return old[id]
   return extract(id,fetch(path),sha)
  except Exception as exc:
   print('::warning::Petition record unavailable',hashlib.sha256(id.encode()).hexdigest()[:12],type(exc).__name__)
   return None
 with ThreadPoolExecutor(6) as pool:
  facts=dict(zip(lookup,pool.map(one,lookup)))
 if any(x.get('detail') for x in lookup.values()) and not any(facts.values()):
  raise ValueError('no verified details')
 meta=resolve(facts,lookup)
 cache.write_text(json.dumps(facts,ensure_ascii=False))
 labels={}
 for k,v in meta.items():
  path=lookup[k].get("detail")
  sha=idx["files"].get(path,{}).get("sha256")
  reason=diagnose(path,coverage.get(k,{}),sha,v)
  labels[k]=(reason if reason in ("発言確認","一括審査") else "未確認",reason)
 from collections import Counter
 counts=Counter(reason for _,reason in labels.values())
 print("請願DB 発言照合",dict(counts))
 if counts[FAILED]+counts[CONFLICT]+counts[JOINT]+counts[EMPTY]:
  print("::warning::Petition speech records require recheck")
 return labels
