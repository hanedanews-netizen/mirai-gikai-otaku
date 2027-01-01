import test from "node:test";
import assert from "node:assert/strict";
import {settled,recentPeriod,yearRows,nationalScope,pathsToRecords} from "./coverage.mjs";
test("提出予定・審議中・候補を議決結果に含めない",()=>{
  for (const s of [null,undefined,"unknown","candidate","introduced","preparing"])assert.equal(settled(s),false);
  for (const s of ["enacted","rejected","同意","承認","認定"])assert.equal(settled(s),true);
});
test("年と年度が異なる1〜3月の両端",()=>{
  const input={councils:{"13107":"墨田区","13118":"荒川区","13111":"大田区"},rows:[
    [2022,"13107",1,"A",0,"rejected"],[2027,"13111",2,"B",0,"candidate"],[2027,"13118",3,"C",0,"enacted"]]};
  assert.deepEqual(recentPeriod(2027),[2027,2026,2025,2024,2023,2022]);
  assert.deepEqual(recentPeriod(2027,true),[2027,2026,2025,2024,2023,2022,2021]);
  assert.deepEqual(nationalScope(input,2027,true,"2021"),{count:2,excluded:1,titles:0,decisions:0});
  assert.deepEqual(nationalScope(input,2027,true,"2022"),{count:3,excluded:0,titles:1,decisions:1});
  assert.deepEqual(nationalScope(input,2027,true,"2027"),{count:1,excluded:2,titles:1,decisions:0});
  assert.deepEqual(nationalScope(input,2027,true),{count:3,excluded:0,titles:2,decisions:1});
  assert.deepEqual(nationalScope(input,2027,false,"2027"),{count:3,excluded:0,titles:2,decisions:1});
});
test("年別の件名・結果・資料・確認日を独立に数える",()=>{
  const docs=[{year:2026,checked:"2026-01-21"},{year:2026,checked:"2026-04-03"},{year:2025}];
  const rows=yearRows([2026,2025,2024],[{year:2026,status:"enacted"},{year:2026,status:"candidate"}],docs);
  assert.deepEqual(rows,[{year:2026,docs:2,titles:2,decisions:1,checked:"2026-04-03"},{year:2025,docs:1,titles:0,decisions:0,checked:null},{year:2024,docs:0,titles:0,decisions:0,checked:null}]);
});
test("会議録への手掛かりは入口だけ。重複・非HTTPSを省く",()=>{
  const url="https://c.example.jp/gikai/";
  assert.deepEqual(pathsToRecords({guides:[{url,title:"議事録"}]},[{url,type:"会議録"},{url:"javascript:void(0)",type:"会議録"}]),[{url,title:"議事録"}]);
});
