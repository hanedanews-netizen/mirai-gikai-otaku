(async()=>{
  const base='https://hanedanews.com/gikai/';
  const path=location.pathname.replace(/^\/mirai-gikai-otaku\//,'');
  const url=new URL(base+path+location.search+location.hash);
  if(url.origin!=='https://hanedanews.com'||!url.pathname.startsWith('/gikai/'))return;
  let text='独立版の更新状況を確認できません。';
  try {
    const r=await fetch(base+'council-index.json',{cache:'no-cache',credentials:'omit',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(6000)});
    if(!r.ok)throw Error();
    const data=await r.json();
    if(!data['titles.json']?.sha256||!data['updates.json']?.sha256)throw Error();
    if(data['titles.json'].sha256==='74ad5191362013436c68befb824373c9208e4e6382097bfe6bebabf6f867eec3'&&data['updates.json'].sha256==='cae7728b827808cb27ec6608a8dfa647dd002ecd45b2c1be88ae393bf61732f3'&&data.build==='bwPllll1ENprPzXnXjy7P')return;
    text='公式ポータルに別の版があります。';
  } catch {}
  const n=document.createElement('aside'),a=document.createElement('a');
  n.style.cssText='position:fixed;bottom:0;left:0;width:100%;z-index:99999;background:#fff4c2;color:#162b46;text-align:center;padding:8px 0;font:15px sans-serif';
  n.setAttribute('role','status');
  a.href=url.href;a.textContent='公式ポータルで確認する';a.style.color='#003975';
  n.append(text,' ',a);document.body.append(n);
})();