import copy
import unittest
from daily import add_records, official_records, CODES, NOW, batch, merge, pdf_rows

class Automatic(unittest.TestCase):
    def setUp(self):
        self.code="13111"
        self.url=CODES[self.code][0]
        self.w=dict(code=self.code,bills=[],sources=[],titleIndex=[])
        self.table=[["議案番号","件名","議決結果"],["議案第1号","保育施設条例の改正について","原案可決"]]
        self.page=dict(url=self.url,title=f"{NOW.year}年第4回定例会議決結果",tables=[self.table])
        self.raw=dict(checked=NOW.isoformat(),pages=[self.page]+[dict(url=u) for u in CODES[self.code][1:]],errors=[],remaining=False,code=self.code)
    def run_batch(self):
        return merge(copy.deepcopy(self.w),batch(self.raw,self.code),str(NOW.date()))
    def test_partial(self):
        for k,v in (("errors",["503"]),("pages",[]),("remaining",True)):
            with self.assertRaises(ValueError):batch({**self.raw,k:v},self.code)
        self.table.append(["議案第2号"])
        with self.assertRaises(ValueError):self.run_batch()
        self.assertEqual(self.w["bills"],[])
    def test_complete_file_does_not_imply_complete_rows(self):
        self.page.update(pdf=True,method="text",text=(
            f"{NOW.year}年第4回定例会議決結果表\n議案番号　件名　議決結果\n"+" "*190+"議案第3号　原案可決\n\f"))
        documents=official_records(self.raw,self.code)
        self.assertEqual(len(documents),1)
        with self.assertRaises(ValueError):self.run_batch()
        new=add_records(copy.deepcopy(self.w),documents)
        self.assertEqual(new["bills"],[])
        self.assertEqual(len(new["changes"]),1)
        self.assertEqual(add_records(copy.deepcopy(new),documents),new)
        self.page["text"]=self.page["text"].rstrip()
        self.assertEqual(official_records(self.raw,self.code),[])
        self.raw["remaining"]=True
        with self.assertRaises(ValueError):official_records(self.raw,self.code)

    def test_untrusted_source(self):
        self.raw["pages"].append(dict(url="https://example.org/report.pdf"))
        with self.assertRaises(ValueError):self.run_batch()

    def test_unsupported_second_document(self):
        self.raw["pages"].append(dict(url=self.url+"more.pdf",pdf=True,method="text",
            text=f"{NOW.year}年第4回定例会議決結果 全3件"))
        with self.assertRaises(ValueError):self.run_batch()

    def test_explicit_other_decision(self):
        self.table[1][-1]="同意"
        self.w["sources"].append(dict(year=NOW.year,url=self.url,title="第4回定例会"))
        self.w["titleIndex"].append(dict(source=self.url,name=self.table[1][1],number=""))
        new=self.run_batch()
        self.assertFalse(new["titleIndex"])
        self.assertEqual(new["bills"][0]["status"],"同意")
        self.assertEqual(new["bills"][0]["number"],"議案第1号")

    def test_update(self):
        self.w=self.run_batch()
        self.assertEqual(self.w["bills"][0]["status"],"enacted")
        self.assertEqual(self.run_batch(),self.w)
        self.table[1][-1]="否決"
        self.assertEqual(self.run_batch()["bills"][0]["status"],"rejected")
        self.table[1][-1]="提出予定"
        with self.assertRaises(ValueError):self.run_batch()
    def test_candidate(self):
        for row in self.table:row.pop()
        self.w=self.run_batch()
        self.assertFalse(self.w["bills"])
        self.assertEqual(len(self.w["titleIndex"]),1)
    def test_pdf(self):
        p=dict(method="text",text="全1件\n議案番号 件名 議決結果\n議案第1号 保育施設条例改正 可決\f")
        self.assertEqual(len(pdf_rows(p)),1)
        with self.assertRaises(ValueError):pdf_rows({**p,"text":p["text"].replace("全1","全2")})
        with self.assertRaises(ValueError):pdf_rows({**p,"text":p["text"].rstrip()})
        self.assertFalse(pdf_rows({**p,"method":"ocr"}))
