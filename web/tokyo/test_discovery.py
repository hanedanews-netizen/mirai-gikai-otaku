import unittest
from discovery import rank, vendor, bulletin
from discovery_pdf import agreement

class Discovery(unittest.TestCase):
    def test_navigation(self):
        self.assertIsNotNone(rank("会議の状況","",{2026}))
        self.assertIsNotNone(rank("令和8年の会議","会議の状況",{2026}))
        self.assertIsNone(rank("令和4年の会議","会議の状況",{2026}))
        self.assertFalse(vendor("https://fakekaigiroku.net/"))
        self.assertIsNone(bulletin({"title":"広報第5号令和8年2月"}, {2026}))

    def test_orders(self):
        text="令和8年第1回臨時会\n議案番号 件名 議決年月日 結果\n議案第1号 道路の認定の件 1月3日 可決"
        p=dict(text=text,rawOrder=text,url="https://example.org/test.pdf")
        self.assertEqual(agreement(p)["tables"][0][1],["議案第1号","道路の認定の件"])
        p["rawOrder"]+="\n議案第2号"
        self.assertNotIn("tables",agreement(p))
        p["text"]=p["rawOrder"]
        self.assertNotIn("tables",agreement(p))
