from io import BytesIO
from zipfile import ZipFile
import unittest
from unittest.mock import patch, Mock

import crawl
from daily import document, supplement, CODES
from recovery import office, alternatives, parse_html, same_meeting


def package(path, xml):
    handle=BytesIO()
    with ZipFile(handle,"w") as z:
        z.writestr(path,xml.encode())
    return handle.getvalue()


class Recovery(unittest.TestCase):
    def test_office_titles_only(self):
        doc = """<document><body><p><t>2025年第1回定例会議案一覧</t></p><tbl>
        <tr><tc><t>番号</t></tc><tc><t>件名</t></tc><tc><t>結果</t></tc></tr>
        <tr><tc><t>第1号</t></tc><tc><t>施設条例の制定について</t></tc><tc><t>可決</t></tc></tr>
        </tbl></body></document>"""
        parsed=office(package("word/document.xml",doc))
        self.assertEqual(document(dict(parsed,url="url"),"01000")["rows"][0][2],"")
        with self.assertRaises(ValueError):
            office(package("word/document.xml",doc.replace("<tbl>","<tbl><vMerge/>")))

    def test_sheet_rejects_formulas(self):
        xml="""<worksheet><sheetData>
        <row><c r="A1" t="inlineStr"><t>2025年第2回定例会議案一覧</t></c></row>
        <row><c r="A2" t="inlineStr"><t>議案番号</t></c><c r="B2" t="inlineStr"><t>議案名</t></c></row>
        <row><c r="A3"><v>1</v></c><c r="B3" t="inlineStr"><t>施設条例の制定について</t></c></row>
        </sheetData></worksheet>"""
        path="xl/worksheets/sheet1.xml"
        self.assertEqual(office(package(path,xml))["tables"][0][-1][0],"1")
        with self.assertRaises(ValueError):
            office(package(path,xml.replace("<v>","<f>X</f><v>")))

    def test_alternate(self):
        html="""<a onclick="location.href='/b.html'">議会だより</a>
        <a href="javascript:run()">議案</a>"""
        self.assertEqual(list(alternatives(parse_html(html.encode()),"https://a.jp/")),
                         [("https://a.jp/b.html","議会だより")])
        title="令和7年第1回定例会議決結果"
        self.assertTrue(same_meeting(title,dict(title=title,tables=[1])))
        self.assertFalse(same_meeting(title,dict(title=title,more=True,tables=[1])))

    def test_independent_batch(self):
        code="01000"
        ward=dict(code=code,sources=[],bills=[])
        page=dict(title="令和7年第2回定例会議案一覧",url=CODES[code][0],
                  tables=[[["番号","件名"],["臨第1号議案","施設条例の制定について"]]])
        raw=dict(code=code,checked="2026-01-01",remaining=False,errors=[],supplements=[page])
        new,n=supplement(ward,raw)
        self.assertEqual((n,len(new["titleIndex"]),new["bills"]),(1,1,[]))
        self.assertEqual(supplement(new,raw)[1],0)
        with self.assertRaises(ValueError):
            supplement(ward,dict(raw,errors=[["url","503"]]))
        page["tables"][0].append(["第2号"])
        self.assertEqual(supplement(ward,raw),(ward,0))

    @patch("crawl.time.sleep")
    @patch("crawl.requests.Session")
    def test_only_one_503_retry(self,session,sleep):
        code="01000"
        robot=Mock(status_code=200,ok=True,text="User-agent: *\\nAllow: /")
        failed=Mock(status_code=503,headers={})
        cm=Mock()
        cm.__enter__=Mock(return_value=failed)
        cm.__exit__=Mock(return_value=False)
        session.return_value.get.side_effect=[robot,cm,cm]
        with patch.dict(crawl.SEEDS,{code:[CODES[code][0]]}), patch("crawl.recovery.targets",return_value=set()):
            result=crawl.collect(code)
        self.assertEqual(result["recovery"]["retry503"],1)
        self.assertEqual(session.return_value.get.call_count,3)
        sleep.assert_any_call(15)
