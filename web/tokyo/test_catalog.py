import unittest
from unittest.mock import patch

from daily import batch, official_records, CODES, NOW, document
from documents_scan import read_pdf


class Catalog(unittest.TestCase):
    def setUp(self):
        self.code="13111"
        self.pages=[dict(url=u) for u in CODES[self.code]]
        self.raw=dict(pages=self.pages, code=self.code, checked=NOW.isoformat(), errors=[], remaining=False)
        self.meeting=f"令和{NOW.year-2018}年({NOW.year}年)第1回定例会"
        self.table=[["議案番号","件名","議決結果"],["第1号","子育て支援条例の制定について","可決・認定"]]
        self.pages[0].update(title=self.meeting+"議決結果",tables=[self.table])

    def test_independent_titles(self):
        with self.assertRaises(ValueError):batch(self.raw,self.code)
        docs=batch(self.raw,self.code,titles_only=True)
        self.assertEqual(docs[0]["rows"],[["第1号","子育て支援条例の制定について",""]])
        self.assertEqual(official_records(self.raw,self.code)[0]["year"],NOW.year)
        self.table.append(["第2号","", "原案可決"])
        with self.assertRaises(ValueError):batch(self.raw,self.code,titles_only=True)

    def test_mismatch_and_pagination(self):
        self.pages[0]["title"]=self.meeting.replace(str(NOW.year),str(NOW.year-1))+"議決結果"
        self.assertEqual(official_records(self.raw,self.code),[])
        with self.assertRaises(ValueError):batch(self.raw,self.code,titles_only=True)
        self.pages[0].update(title=self.meeting+"議決結果",more=True)
        self.assertEqual(official_records(self.raw,self.code),[])
        with self.assertRaises(ValueError):batch(self.raw,self.code,titles_only=True)

    def test_unreadable_scan_never_used(self):
        with patch("documents_scan.command",side_effect=["Pages: 13","\f"*13]):
            data=read_pdf(b"%PDF test %%EOF","議案")
        self.pages.append(dict(url=self.pages[0]["url"]+"book.pdf",pdf=True,**data))
        self.assertEqual(len(official_records(self.raw,self.code)),1)
        with self.assertRaises(ValueError):batch(self.raw,self.code,titles_only=True)
        self.raw["remaining"]=True
        with self.assertRaises(ValueError):official_records(self.raw,self.code)

    def test_compact_catalog(self):
        t=f"{NOW.year}年第1回定例会議案目録\n1 議案第8号 子育て支援条例の制定について\f"
        p=dict(url="https://example.org",pdf=True,text=t,rawOrder=t,method="text",pageCount=1)
        self.assertEqual(document(p,self.code)["rows"][0][2],"")
        with self.assertRaises(ValueError):document({**p,"rawOrder":"別の件名"},self.code)

    def test_caption_guards(self):
        self.table[1][-1]="可決"
        for caption in ("委員会採決結果","議決結果速報","全3件","議決結果（案）"):
            self.pages[0]["captions"]=[caption]
            for limited in (True,False):
                with self.assertRaises(ValueError):batch(self.raw,self.code,titles_only=limited)
            self.assertEqual(official_records(self.raw,self.code),[])

    def test_unrelated_meeting(self):
        self.pages[0]["title"]=f"{NOW.year}年第1回教育会議議決結果"
        with self.assertRaises(ValueError):batch(self.raw,self.code)
        self.assertEqual(official_records(self.raw,self.code),[])

    def test_missing_download(self):
        self.raw["errors"]=[["https://example.org/","HTTP 503"]]
        with self.assertRaises(ValueError):official_records(self.raw,self.code)
        with self.assertRaises(ValueError):batch(self.raw,self.code,titles_only=True)
