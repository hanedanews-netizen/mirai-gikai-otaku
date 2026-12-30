import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { billType, types } from "./types.mjs";

const examples = JSON.parse(readFileSync(new URL("./examples.json", import.meta.url), "utf8"));
test("記録済みの件名と期待分類", () => {
  assert.equal(examples.length,78);
  assert.equal(new Set(examples.map(e=>JSON.stringify([e.code,e.year,e.number,e.title]))).size,78);
  for (const {title,expected} of examples) {
    assert.ok(types.includes(expected));
    assert.equal(billType(title), expected, title);
  }
});
test("曖昧な件名、議題の併記、別の行為", () => {
  for (const title of [null,42,"",{}, "条例・予算", "一般会計補正予算専決処分報告る条例の制定について", "補正予算と条例の一括審議", "一般会計補正予算に対する附帯決議案",
    "条例改正を求める意見書の提出を求める陳情", "契約の変更についての請願", "予算特別委員会の設置について",
    "決算審査報告", "専決処分事項の指定の変更について", "財産の処分", "同意を求めることについて",
    "指定管理者候補者の選定結果について", "契約条例の改正案の撤回", "令和７年度予算の執行状況"]) {
    assert.equal(billType(title),"その他",String(title));
  }
});
test("表記揺れ・主題と行為の区別", () => {
  for (const [title,expected] of [
    ["教育予算の増額を求める意見書（案）","意見書"],
    ["一般会計 補正予算（第３号）案","予算"],
    ["専決処分の承認について（一般会計補正予算）","専決処分"],
    ["指定管理者の指定手続に関する条例の制定","条例"],
    ["給食配送車の購入契約の締結","契約"],
    ["学校給食配送車の取得について","財産取得"],
    ["人権擁護委員候補者の推薦につき意見を求めることについて","人事"],
    ["用地取得特別会計歳入歳出決算の認定","決算"],
    ["中央公園の指定管理者の指定期間の変更について","指定管理者"],
  ]) assert.equal(billType(title),expected,title);
});

test("財産の取得変更と契約の変更を分ける",()=>{
  assert.equal(billType("財産の取得の変更について"),"財産取得");
  assert.equal(billType("車両の購入契約の変更について"),"契約");
  assert.equal(billType("財産の取得の変更に関する陳情"),"その他");
});

test("脚注・特別会計と結合の可能性のある件名",()=>{
  assert.equal(billType("市個人情報保護条例※２"),"条例");
  assert.equal(billType("令和5年度立川市特別会計介護保険事業予算"),"予算");
  assert.equal(billType("特別会計予算会計補正予算(第9号)"),"その他");
});

test("意見書の主張と撤回手続き、装置取得の判別",()=>{
  assert.equal(billType("方針撤回を求める意見書"),"意見書");
  assert.equal(billType("議案の撤回について"),"その他");
  assert.equal(billType("サーバー装置の取得について"),"財産取得");
  assert.equal(billType("手数料条例を改正する条例建築基準法の改正に伴うものです。"),"その他");
});
