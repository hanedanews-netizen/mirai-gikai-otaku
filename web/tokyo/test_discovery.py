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


class Backfill(unittest.TestCase):
    def setUp(self):
        self.url="https://example.org/agenda.pdf"
        self.text="令和6年3月定例会 議案番号 件名 議決年月日 結果\n議案第1号 町立図書館の設置に\nついて 3月1日 可決\n"
        self.p=dict(url=self.url,label="",pdf=True,rawOrder=self.text,text=self.text)

    def test_rows(self):
        from archive_titles import numbered_lines
        self.assertEqual(numbered_lines(self.p)["rows"],[["議案第1号","町立図書館の設置について",""]])
        self.assertIsNone(numbered_lines(dict(self.p,label="令和7年定例会")))
        self.assertIsNone(numbered_lines(dict(self.p,text=self.text.replace("図書館","公民館"))))
        bad=self.text+"議案第2号 不完全な"
        self.assertIsNone(numbered_lines(dict(self.p,text=bad,rawOrder=bad)))

    def test_dated(self):
        from archive_titles import dated_table
        t=[["議案番号","件名","議決年月日"],["議案第4号","財産の取得について","令和6年2月3日"]]
        p=dict(url=self.url,title="議決結果",tables=[t])
        self.assertEqual(dated_table(p)["year"],2024)
        self.assertIsNone(dated_table(dict(p,more=True)))
        t.append(["議案第5号","財産の取得について","令和7年2月3日"])
        self.assertIsNone(dated_table(p))

    def test_minutes(self):
        from archive_titles import minutes
        item="議案第3号財産の取得について"
        text="令和5年第1回臨時会 議事日程 日程第2"+item+" 出席議員 12名 ○議長 "+item+"を議題とします。\f"
        p=dict(url=self.url,text=text,method="text",pdf=True,pageCount=1)
        self.assertEqual(minutes(p)["year"],2023)
        self.assertIsNone(minutes(dict(p,text=text.replace(item,"議案第3号財産の譲渡について",1))))
        self.assertIsNone(minutes(dict(p,pageCount=2)))

    def test_grid(self):
        from discovery_pdf import grid_agreement
        t=[["議案番号","件名"],["議案第1号","町立図書館の設置について"]]
        p=dict(self.p,grids=[t])
        self.assertIn("tables",grid_agreement(p))
        t[1][1]="町立公民館の設置について"
        self.assertNotIn("tables",grid_agreement(p))

    def test_missing_first(self):
        from discovery import explore_links
        from datetime import datetime
        w=dict(code="99999",sources=[dict(url=self.url+str(y),year=y,title=str(y)+"年議決結果") for y in range(2022,2027)],
               bills=[],titleIndex=[dict(source=self.url+"2026")])
        events=[]
        def read(u):
            events.append(u)
            raise ValueError("HTTP 404")
        result=explore_links(w,[],read,lambda u:True,datetime(2026,6,1),2026)
        self.assertEqual(len(events),4)
        self.assertNotIn(self.url+"2026",events)
        self.assertEqual(result["errors"]["HTTP 404"],4)

    def test_gateways(self):
        from discovery import gateway
        self.assertTrue(gateway("くらし・行政",0))
        self.assertTrue(gateway("市政の情報",1))
        self.assertFalse(gateway("くらし・行政",4))
        self.assertFalse(gateway("くらしのアンケート",0))

    def test_backfill(self):
        from daily import backfill,CODES
        code=next(iter(CODES))
        url=CODES[code][0]
        old=dict(code=code,bills=[],sources=[dict(url=url,title="令和6年3月定例会",year=2024)],
                 titleIndex=[dict(name="道路の認定について",number="",source=url)])
        fresh=dict(name="道路の認定について",number="議案第1号",source=url)
        result=backfill(old,dict(checked="2026-12-29",titleIndex=[fresh]))
        self.assertEqual(result["titleIndex"],[fresh])
        self.assertFalse(result["bills"])
        with self.assertRaises(ValueError):backfill(result,dict(titleIndex=[fresh]))

    def test_alias(self):
        from archive_titles import duplicate_alias
        w=dict(bills=[],titleIndex=[dict(number="第5号",name="物品の購入について",source=self.url)],
               sources=[dict(url=self.url,year=2025)])
        d=dict(year=2025,rows=[["第5号議案","物品の購入について",""]])
        self.assertTrue(duplicate_alias(w,[d]))
        self.assertFalse(duplicate_alias(w,[dict(d,year=2026)]))
