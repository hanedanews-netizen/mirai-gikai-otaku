from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
import crawl
from discovery import archive_rank
from gap_recovery import recover


class EntryTest(TestCase):
    def test_hints_only(self):
        self.assertIsNotNone(archive_rank("令和6年分の資料", "議会の記録", {2024}))
        self.assertIsNone(archive_rank("令和5年分の資料", "議会の記録", {2024}))
        self.assertIsNone(archive_rank("令和6年分の資料", "一般行政", {2024}))
        self.assertIsNone(archive_rank("一般質問", "議会の記録", {2024}))

    def test_reject_ambiguous_robots(self):
        with patch("crawl.requests.Session") as session:
            response=SimpleNamespace(status_code=200,text="<html><title>404</title></html>")
            session.return_value.get.return_value=response
            result=crawl.collect("01000",explore=True,snapshot=self.ward,previous=set())
            self.assertFalse(result["pages"])
            self.assertIn("robots unavailable",result["errors"])
            self.assertTrue(all(call.args[0].endswith("/robots.txt")
                                for call in session.return_value.get.call_args_list))

    def setUp(self):
        from urllib.parse import urljoin
        self.host=urljoin(crawl.SEEDS["01000"][0],"/")
        self.ward=dict(code="01000",name="試験町",url=self.host,sources=[],bills=[])
        self.page=dict(title="令和7年第2回試験町議会定例会",url=self.host+"meeting",
            label="本会議",itemLines=["議案第1号試験町手数料条例","議案第2号試験町一般会計予算"])
        self.run_pages=lambda *pages:recover(self.ward,dict(code="01000",checked="2026-12-30",pages=pages),2026)
        ctx=patch.dict("daily.CODES",{"01000":[self.host]})
        ctx.start()
        self.addCleanup(ctx.stop)

    def test_temporary_robots_failure(self):
        with patch("crawl.requests.Session") as session, patch("crawl.time.sleep") as sleep:
            session.return_value.get.side_effect=[
                SimpleNamespace(status_code=503,headers={}),
                SimpleNamespace(status_code=200,text="User-agent: *\nDisallow: /",ok=True)]
            result=crawl.collect("01000",explore=True,snapshot=self.ward,previous=set())
            self.assertIn("robots excluded",result["errors"])
            sleep.assert_any_call(15)
            self.assertEqual(session.return_value.get.call_count,2)

    def test_titles_only(self):
        result=self.run_pages(self.page)
        self.assertEqual(result["bills"],[])
        self.assertEqual(result["sources"][0]["year"],2025)
        self.assertEqual(len(result["titleIndex"]),2)
        self.assertTrue(all(set(t)=={"source","number","name"} for t in result["titleIndex"]))
        self.assertEqual(recover(result,dict(code="01000",checked="2026-12-30",pages=[self.page]),2026),result)

    def test_sparse_year(self):
        from recovery import gaps
        from discovery import rank
        self.assertIsNotNone(rank("議案・請願・陳情一覧","",{2025}))
        self.assertIsNone(rank("請願・陳情一覧","",{2025}))
        from gap_html import NUMBER
        for kind in ("請願","陳情"):
            self.assertIsNone(NUMBER.match(kind+"第1号試験町手数料条例"))
        ward=self.run_pages(self.page)
        self.assertIn(2025,gaps(ward,2026))
        other=dict(self.page,url=self.host+"more",itemLines=[
            "議案第3号試験町公園条例","議案第4号試験町道路条例"])
        added=recover(ward,dict(code="01000",checked="2026-12-30",pages=[other]),2026)
        self.assertEqual(len(added["titleIndex"]),4)
        other["itemLines"][0]="議案第1号試験町公園条例"
        self.assertEqual(recover(ward,dict(code="01000",checked="2026-12-30",pages=[other]),2026),ward)
        full=dict(ward,titleIndex=[dict(ward["titleIndex"][0],number=str(i)) for i in range(10)])
        self.assertIn(2025,gaps(full,2026))
        self.assertNotIn(2025,gaps(dict(full,code="01201"),2026))
        self.assertNotIn(2025,gaps(dict(full,titleIndex=[dict(full["titleIndex"][0],number=str(i)) for i in range(101)]),2026))

    def test_reserved(self):
        for other in (dict(url="https://foreign.example/"),dict(label="令和6年臨時会"),
                      dict(more=True),dict(title="令和7年度試験町定例会"),
                      dict(title="令和7年試験町定例会の提案理由"),
                      dict(itemLines=["議案第1号試験町手数料条例","議案第2号試験町予算に対する附帯決議"])):
            self.assertEqual(self.run_pages(dict(self.page,**other)),self.ward)

    def test_conflicting_doc(self):
        conflict=dict(self.page,url=self.host+"mirror",
                      itemLines=["議案第1号試験町水道条例","議案第2号試験町一般会計予算"])
        self.assertEqual(self.run_pages(self.page,conflict),self.ward)


class SupplementalEvidence(TestCase):
    ward = {"name":"青空町","code":"00000","url":"https://council.example/"}
    title = "青空町手数料条例の一部を改正する条例"

    def test_split_calendar(self):
        from gap_html import extract
        grid=[["","議案番号","件名","議決年月日","議決年月日","議決年月日","結果"],
              ["1","議案第3号",self.title,"7","3","15","否決"]]
        p=dict(title="青空町議会 本会議(2025年)",tables=[grid],url=self.ward["url"])
        self.assertEqual(extract(p,self.ward)["rows"],[["議案第3号",self.title,""]])
        for date in [["6","3","1"],["7","2","30"],["","1","2"]]:
            grid[1][3:6]=date
            self.assertIsNone(extract(p,self.ward))
        p["tables"]=[[["番号","件名等","議決月日","結果"],["議案第3号",self.title,"3月8日","否決"]]]
        self.assertEqual(extract(p,self.ward)["rows"],[["議案第3号",self.title,""]])
        p["tables"][0][1][2]=""
        self.assertIsNone(extract(p,self.ward))

    def test_plain_pdf_field(self):
        from discovery import pdf_target
        def field(path):
            return ('<input id="viewbag-url" type="hidden" value="'+path+'"/>').encode()
        self.assertEqual(pdf_target(field('/a/1.pdf'),self.ward['url']),self.ward['url']+'a/1.pdf')
        for bad in ['//other/a.pdf','javascript:foo','/a/../b.pdf','/a.pdf?t=x','/u.exe']:
            self.assertIsNone(pdf_target(field(bad),self.ward['url']))
        self.assertIsNone(pdf_target(field('/a.pdf')*2,self.ward['url']))

    def test_separate_pages(self):
        from gap_pdf import repeated_agenda
        line="日程第2議案第3号"+self.title+"について(町長提出)"
        head="令和7年第1回青空町議会定例会会議録 議事日程"
        def decode(text):
            return repeated_agenda(dict(pdf=True,method='text',text=text,url=self.ward['url'],
                pageCount=text.count("\f"),label="定例会"),self.ward)
        self.assertEqual(decode(head+line+"\f"+line+"\f")['rows'],[["議案第3号",self.title+"について",""]])
        for text in [head+line*2+"\f末尾\f",head+line+"\f"+line.replace("手数料","保険料")+"\f",
                     head.replace("青空町","他町")+line+"\f"+line+"\f",
                     head+line+"\f議事日程令和6年9月"+line+"\f"]:
            self.assertIsNone(decode(text))

    def test_voting_matrix(self):
        from gap_grid import extract
        header="令和7年5月定例会議決結果一覧表【議案】青空町議会区分番号案件名議決結果"
        line="第24号"+self.title+"R7.5.22"
        p=dict(pdf=True,url=self.ward['url'],method='text',pageCount=1,
               text=header+line+"○○○\f",rawOrder=header+line+"原案可決\f")
        self.assertEqual(extract(p,self.ward)['rows'],[["第24号",self.title,""]])
        p["rawOrder"]=p["rawOrder"].replace("手数料","保険料")
        self.assertIsNone(extract(p,self.ward))

    def test_date_column_before_name(self):
        from agenda_evidence import evidence
        def parse(stamp):
            text=("令和7年青空町議会定例会 議案番号 議決年月日 議件名 結果\n"
                  "議案第3号 "+stamp+" "+self.title+" 原案可決\f")
            from archive_titles import numbered_lines
            p=dict(pdf=True,method="text",pageCount=1,text=text,rawOrder=text,url=self.ward["url"])
            self.assertIsNone(numbered_lines(p))
            return evidence(p)
        self.assertEqual(parse("R7.3.22")["rows"],[["議案第3号",self.title,""]])
        self.assertIsNone(parse("R6.3.22"))
        self.assertIsNone(parse("R7.2.30"))

    def test_optional_html_end(self):
        from discovery import complete_html
        for end in (b"</body>",b"</body>\n<!-- /body -->",b"</body></html>"):
            self.assertTrue(complete_html(b"<html><body>OK"+end))
        for end in (b"",b"</bo",b"</body><div>",b"</body><!--"):
            self.assertFalse(complete_html(b"<html><body>cut"+end))
