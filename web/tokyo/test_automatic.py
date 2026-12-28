import copy
import unittest
from daily import CODES, NOW, batch, merge, pdf_rows

class Automatic(unittest.TestCase):
    def setUp(self):
        self.code="13111"
        self.url=CODES[self.code][0]
        self.w=dict(code=self.code,bills=[],sources=[],titleIndex=[])
        self.table=[["議案番号","件名","議決結果"],["議案第1号","保育施設条例の改正について","原案可決"]]
        self.page=dict(url=self.url,title=f"{NOW.year}年第4回定例会議決結果",tables=[self.table])
        self.raw=dict(pages=[self.page]+[dict(url=u) for u in CODES[self.code][1:]],errors=[],remaining=False,code=self.code)
    def run_batch(self):
        return merge(copy.deepcopy(self.w),batch(self.raw,self.code),str(NOW.date()))
    def test_partial(self):
        for k,v in (("errors",["503"]),("pages",[]),("remaining",True)):
            with self.assertRaises(ValueError):batch({**self.raw,k:v},self.code)
        self.table.append(["議案第2号"])
        with self.assertRaises(ValueError):self.run_batch()
        self.assertEqual(self.w["bills"],[])
    def test_unsupported_second_document(self):
        self.raw["pages"].append(dict(url=self.url+"more.pdf",pdf=True,method="text",
            text=f"{NOW.year}年第4回定例会議決結果 全3件"))
        with self.assertRaises(ValueError):self.run_batch()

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
        p=dict(method="text",text="全1件\n議案番号 件名 議決結果\n議案第1号 保育施設条例改正 可決")
        self.assertEqual(len(pdf_rows(p)),1)
        with self.assertRaises(ValueError):pdf_rows({**p,"text":p["text"].replace("全1","全2")})
        self.assertFalse(pdf_rows({**p,"method":"ocr"}))
