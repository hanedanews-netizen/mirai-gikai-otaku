"""Recovery must never invent proposal names, dates or outcomes."""
import unittest

from gap_html import extract


class HtmlEvidenceTest(unittest.TestCase):
    ward={"code":"00000","name":"試験町","url":"https://council.example/"}
    item="試験町手数料条例の一部を改正する条例"

    def page(self, **changes):
        data=dict(url=self.ward["url"]+"results",title="令和6年第2回試験町議会定例会",
                  tables=[[["議案番号","件名","議決日","結果"],
                           ["議案第1号",self.item,"令和6年5月8日","可決"]]])
        return {**data,**changes}

    def test_transpose(self):
        grid=[["議案番号","15","16"],["提出年月日","R6.3.12","R6.3.12"],
              ["件名",self.item,"試験町一般会計予算"],["議決結果","否決","可決"]]
        result=extract(self.page(tables=[grid]),self.ward)
        self.assertEqual(result["rows"],[["議案15",self.item,""],["議案16","試験町一般会計予算",""]])
        grid[1][2]="R7.3.12"
        self.assertIsNone(extract(self.page(tables=[grid]),self.ward))

    def test_formal_number_and_date(self):
        p=self.page(title="試験町議会の結果(令和6年)")
        p["tables"][0][1][0]="議員提出第3号議案"
        p["tables"][0].append(["","会期の決定","",""])
        self.assertEqual(extract(p,self.ward)["rows"],[["議員提出第3号議案",self.item,""]])
        p["tables"][0][1][2]="令和6年2月30日"
        self.assertIsNone(extract(p,self.ward))

    def test_no_guesses(self):
        for patch in [dict(more=True),dict(pdf=True),dict(office=True),dict(url="https://other.example/"),
                      dict(title="令和5年度試験町議会定例会"),dict(title="令和6年第1回他市議会定例会",
                            tables=[[["議案番号","議案名"],["第3号","町営水道整備条例"]]]),
                      dict(heading=["委員会審査報告"]),dict(table_sessions=["令和5年4月臨時会"]),
                      dict(title="令和6年試験町議会定例会の速報")]:
            with self.subTest(patch=patch):
                self.assertIsNone(extract(self.page(**patch),self.ward))

    def test_names_not_headers(self):
        for item in ["議案名一覧表","会期の決定について","試験町保育所条例可決","試験町資料.pdf",
                     "試験町議会議案第14号の審議","試験町予算案…","試験町予算案(第3号"]:
            p=self.page()
            p["tables"][0][1][1]=item
            with self.subTest(item=item):
                self.assertIsNone(extract(p,self.ward))

    def test_repeated_v_conflicting(self):
        p=self.page()
        p["tables"][0].append(p["tables"][0][1][:])
        self.assertEqual(len(extract(p,self.ward)["rows"]),1)
        p["tables"][0][-1][1]="別の工事請負契約の締結について"
        self.assertIsNone(extract(p,self.ward))

    def test_dated_minute(self):
        row="議案第27号"+self.item
        first="令和6年第1回試験町議会定例会会議録議事日程○日程第2"+row+"○日程第3議員派遣について本日の会議に付した事件"
        def check(text):
            p=self.page(tables=[[["発言者","全発言者"],["発言内容",text]]])
            return extract(p,self.ward)
        self.assertIsNone(check(first))
        self.assertEqual(check(first+row)["rows"],[["議案第27号",self.item,""]])

    def test_dated_link_list(self):
        body="会期令和6年3月1日別冊議案議案第39号_試験町一般会計予算(PDF:431キロバイト)"
        page=self.page(title="令和5年度試験町議会定例会",tables=[[[body]]])
        result=extract(page,self.ward)
        self.assertEqual(result["year"],2024)
        self.assertEqual(result["rows"],[["議案第39号","試験町一般会計予算",""]])
        page["tables"]=[[[body.replace("会期","最終更新日")]]]
        self.assertIsNone(extract(page,self.ward))

    def test_split_id(self):
        grid=[["","番号","案件内容","議決結果"],["議案","2",self.item+"議案第2号_"+self.item+"(PDF:4KB)","否決"]]
        self.assertEqual(extract(self.page(tables=[grid]),self.ward)["rows"],[["議案第2号",self.item,""]])
        grid[1][2]=self.item+"議案第3号_"+self.item+"(PDF:4KB)"
        self.assertIsNone(extract(self.page(tables=[grid]),self.ward))

    def test_headerless_requires_confirmation(self):
        grid=[["議案第1号",self.item]]
        self.assertIsNone(extract(self.page(tables=[grid]),self.ward))
        confirmed=[["議案第1号",self.item,"可決"]]
        self.assertEqual(extract(self.page(tables=[grid,confirmed]),self.ward)["rows"],
                         [["議案第1号",self.item,""]])

    def test_section_overlapping_years(self):
        grid=[["議案番号","件名"],["令和6年5月臨時会"]*2,["議第1号",self.item+"本文の表示(PDF32KB)"]]
        result=extract(self.page(title="試験町議会議案一覧",tables=[grid]),self.ward)
        self.assertEqual(result["rows"],[["議第1号",self.item,""]])
        grid.append(["令和7年1月臨時会"]*2)
        self.assertIsNone(extract(self.page(title="試験町議会議案一覧",tables=[grid]),self.ward))
