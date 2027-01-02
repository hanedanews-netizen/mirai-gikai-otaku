import unittest
from gap_bulletin import extract


class BulletinTest(unittest.TestCase):
    ward={"name":"試験町","code":"00000","url":"https://town.example/"}
    text=("令和6年2月発行 試験町議会だより\n令和5年12月定例会 議案等の審議結果\n"
          "議案番号 件 名 採決結果\n議案第1号 令和5年度試験町一般会計予算 原案可決\n"
          "議案第2号 試験町税条例の一部を改正する条例 否決\n\f")

    def run_case(self, text, **extra):
        page=dict(text=text,label="令和6年2月発行 試験町議会だより",url="https://town.example/f.pdf",
                  pdf=True,method="text",pageCount=1)
        return extract({**page,**extra},self.ward)

    def test_meeting_before_publication(self):
        doc=self.run_case(self.text)
        self.assertEqual(doc["year"],2023)
        self.assertEqual(doc["rows"],[["議案第1号","令和5年度試験町一般会計予算",""],
                                      ["議案第2号","試験町税条例の一部を改正する条例",""]])

    def test_evidence_required(self):
        for change in ["12月定例会","令和5年度定例会","令和6年2月発行12月定例会","令和6年発行試験町議会定例会","委員長報告令和5年12月定例会"]:
            self.assertIsNone(self.run_case(self.text.replace("令和5年12月定例会",change)))
        self.assertIsNone(self.run_case(self.text.replace("採決結果","記事")))
        self.assertIsNone(self.run_case(self.text.replace("第2号","第1号")))
        self.assertIsNone(self.run_case(self.text.replace("条例の","条例\nの")))
        self.assertIsNone(self.run_case(self.text.replace("試験町","ほかの市")))
        self.assertIsNone(self.run_case(self.text,method="ocr-review"))
        self.assertIsNone(self.run_case(self.text,url="https://other.example/a.pdf"))
        self.assertIsNone(self.run_case(self.text[:-1]))
        self.assertIsNone(self.run_case(self.text+self.text.replace("令和5年","令和6年"),pageCount=2))

    def test_explicit_opening(self):
        result=self.run_case(self.text.replace("令和5年12月定例会 議案等の審議結果","第4回定例議会\n令和5年12月7日(10時開会)"))
        self.assertEqual(result["year"],2023)
