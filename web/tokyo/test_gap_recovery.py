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

    def test_titles_only(self):
        result=self.run_pages(self.page)
        self.assertEqual(result["bills"],[])
        self.assertEqual(result["sources"][0]["year"],2025)
        self.assertEqual(len(result["titleIndex"]),2)
        self.assertTrue(all(set(t)=={"source","number","name"} for t in result["titleIndex"]))
        self.assertEqual(recover(result,dict(code="01000",checked="2026-12-30",pages=[self.page]),2026),result)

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
