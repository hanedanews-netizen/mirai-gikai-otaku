import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from daily import CODES, batch, scan_evidence, document, parse_tables, NOW, pdf_rows
from documents_scan import reconcile, expand_table, read_pdf

YEAR=NOW.year
SESSION=f"{YEAR}年第1回定例会"
TABLE="""<table><tr><th rowspan="2">議案番号</th><th rowspan="2">件名</th>
<th colspan="2">本会議</th></tr><tr><th>議決月日</th><th>採決結果</th></tr>
<tr><td>第１号議案</td><td>保育施設条例の<br>改正について</td>
<td rowspan="2">3月4日</td><td rowspan="2">原案可決（全会一致）</td></tr>
<tr><td>第２号議案</td><td>指定管理者の指定について</td></tr></table>"""

def expanded(html):
    return expand_table(BeautifulSoup(html,"html.parser").table)


class Tables(unittest.TestCase):
    def test_span(self):
        data=dict(url="https://example.org",title=SESSION,tables=[expanded(TABLE)])
        rows=document(data,"13111")["rows"]
        self.assertEqual(rows,[["第1号議案","保育施設条例の改正について","原案可決"],
                               ["第2号議案","指定管理者の指定について","原案可決"]])
        with self.assertRaises(ValueError):document({**data,"heading":["全3件"]},"13111")
        with self.assertRaises(ValueError):document({**data,"more":True},"13111")

    def test_ambiguous(self):
        with self.assertRaises(ValueError):expanded(TABLE.replace('rowspan="2">3月','rowspan="3">3月'))
        with self.assertRaises(ValueError):parse_tables([expanded(TABLE.replace('原案可決（全会一致）','採決予定'))])
        with self.assertRaises(ValueError):parse_tables([expanded(TABLE.replace('原案可決（全会一致）','〃'))])

    def test_committee_and_compound_decisions(self):
        with self.assertRaises(ValueError):parse_tables([expanded(TABLE.replace("本会議","委員会"))])
        with self.assertRaises(ValueError):parse_tables([expanded(TABLE.replace("全会一致","賛成少数"))])
        with self.assertRaises(ValueError):
            pdf_rows(dict(method="text",text="全1件\n議案番号 件名 議決結果\n議案第1号 保育施設の設置条例 修正可決\f"))
        with self.assertRaises(ValueError):
            document(dict(url="https://example.org",title=SESSION+"委員会審査結果",tables=[expanded(TABLE)]),"13111")

    def test_aliases(self):
        rows=parse_tables([[["議案番号","事件名","本会議議決結果"],
            ["議案第1号(PDF:15KB)","保育施設の設置条例","12月1日原案可決"],
            ["議案第2号","子育て支援条例","同上"]]])
        self.assertEqual(rows[0][0],"議案第1号")
        self.assertEqual(rows[1][2],"原案可決")

    def test_ocr_only_candidates(self):
        text=SESSION+"議案一覧\n全1件\n議案番号件名議決結果\n議案第1号子育て支援条例の制定について原案可決\f"
        p=dict(url="https://example.org",pdf=True,method="ocr-consensus",text=text,pageCount=1)
        self.assertEqual(document(p,"13111")["rows"],[["議案第1号","子育て支援条例の制定について",""]])
        with self.assertRaises(ValueError):pdf_rows({**p,"pageCount":2})
        with self.assertRaises(ValueError):pdf_rows({**p,"text":text.replace("全1件","全3件")})
        with self.assertRaises(ValueError):pdf_rows({**p,"text":text.replace("原案可決","不明")})

    def test_disagreement(self):
        with patch("documents_scan.command",side_effect=["Pages: 1","\f"]),patch(
                "documents_scan.ocr_page",side_effect=[("子育て支援条例 可決",90),("子育て支援条例 否決",90)]):
            scan=read_pdf(b"%PDF test %%EOF","議案")
            with self.assertRaises(ValueError):document(scan,"13111")

    def test_reference_only(self):
        p=dict(method="ocr-review",pageCount=1,url="https://example.org/file",
               text=SESSION+"議案一覧\n可決\f",alternate=SESSION+"議案一覧\n否決\f",confidence=88)
        raw=dict(pages=[dict(links={p["url"]:SESSION+"議案一覧"})])
        self.assertEqual(scan_evidence(p,raw),(SESSION,"議案一覧"))
        with self.assertRaises(ValueError):document(p,"13111")
        self.assertIsNone(scan_evidence({**p,"alternate":"別の議会\f"},raw))

    def test_ignore_page_counter_not_content(self):
        text=SESSION+"議案一覧\n全1件\n議案番号件名\n議案第1号保育施設条例の改正について"
        p=dict(pdf=True,url="https://example.org",method="ocr-review",text=text+"\n-1-\f",
               alternate=text+"\n1ページ\f",pageCount=1,confidence=93)
        self.assertEqual(document(p,"13111")["rows"][0][2],"")
        with self.assertRaises(ValueError):document({**p,"alternate":p["alternate"].replace("改正","廃止")},"13111")
        with self.assertRaises(ValueError):document({**p,"method":"ocr-reference"},"13111")

    def test_official_session_required(self):
        text=SESSION+"議案一覧\n全1件\n議案番号件名\n議案第1号保育施設条例の改正について\f"
        pages=[dict(url=u) for u in CODES["13111"]]
        url=pages[0]["url"]+"agenda.pdf"
        pages[0]["links"]={url:SESSION+"議案一覧"}
        pages.append(dict(url=url,pdf=True,**reconcile([text,text],79.999,1)))
        raw=dict(code="13111",pages=pages,remaining=False,errors=[])
        with self.assertRaises(ValueError):batch(raw,"13111")
        pages[-1]=dict(url=url,pdf=True,**reconcile([text,text],93,1))
        self.assertEqual(len(batch(raw,"13111")),1)
        pages[0]["links"][url]=SESSION.replace("第1","第2")+"議案一覧"
        with self.assertRaises(ValueError):batch(raw,"13111")

    def test_grid(self):
        p=dict(url="https://example.org",pdf=True,method="text",pageCount=1,
            grids=[[["議案番号","件名","議決結果"],["議案第1号","子育て支援条例","可決"]]],
            text=SESSION+"議決結果\n議案番号 件名 議決結果\n議案第1号 子育て支援条例 可決\f")
        self.assertEqual(document(p,"13111")["rows"][0][2],"可決")
        with self.assertRaises(ValueError):pdf_rows({**p,"text":p["text"].replace("支援","応援")})
        with self.assertRaises(ValueError):pdf_rows({**p,"text":p["text"].replace("可決","否決")})
