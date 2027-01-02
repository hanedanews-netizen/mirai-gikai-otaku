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
               bills=[],titleIndex=[dict(source=self.url+"2025")])
        events=[]
        def read(u):
            events.append(u)
            raise ValueError("HTTP 404")
        result=explore_links(w,[],read,lambda u:True,datetime(2026,6,1),2026)
        self.assertEqual(len(events),4)
        self.assertNotIn(self.url+"2025",events)
        events.clear()
        day=datetime.fromordinal(28*26000-99999%28)
        result=explore_links(w,[],read,lambda u:True,day,2026)
        self.assertEqual(len(events),5)
        self.assertEqual(events[-1],self.url+"2025")
        self.assertEqual(result["errors"]["HTTP 404"],5)

    def test_image_map_navigation(self):
        from discovery import explore_links
        from datetime import datetime
        base="https://example.org/"
        def read(url):
            content='<area href="admin/" alt="試験町 行政情報">' if url==base else ""
            return ('<html><head><meta charset="utf-8"><title>試験町</title></head><body><map>'+content+'</map></body></html>').encode(),url
        result=explore_links(dict(code="99999",sources=[],bills=[]),[base],read,
            lambda u:u.startswith(base),datetime(2027,1,1),2027)
        self.assertIn(base+"admin/",[p["url"] for p in result["pages"]])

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


class AgendaEvidence(unittest.TestCase):
    def page(self, row):
        t="令和6年第1回定例会 議決結果\n"+row+"\f"
        return dict(pdf=True,text=t,rawOrder=t,method="text",label="議決結果",pageCount=1,url="https://example.org/list.pdf")

    def test_proven_row(self):
        from agenda_evidence import evidence
        p=self.page("議案第11号 道路の認定の件 令和6年3月4日 可決")
        self.assertEqual(evidence(p)["rows"],[["議案第11号","道路の認定の件",""]])
        self.assertIsNone(evidence(dict(p,text=p["text"].replace("道路","路線"))))
        self.assertIsNone(evidence(dict(p,label="令和4年3月会議")))
        self.assertIsNone(evidence(dict(p,pageCount=2)))
        self.assertIsNone(evidence(self.page("議案第11号 道路の認定の件 R5.3.4 可決")))
        self.assertIsNone(evidence(self.page("議案第11号 道路の認定の件")))

    def test_schedule(self):
        from agenda_evidence import evidence
        p=self.page("議事日程\n日程第2 議案第1号 道路の認定の件\n日程第3 報告")
        self.assertEqual(evidence(p)["year"],2024)
        self.assertIsNone(evidence(dict(p,rawOrder=p["rawOrder"].replace("第3","第5"))))

    def test_sitemap(self):
        from discovery import sitemap_entries
        xml=b'<urlset xmlns="https://example.org/schema"><url><loc>https://example.org/gikai/gian.html</loc></url><url><loc>https://others.invalid/gikai/a</loc></url><url><loc>https://example.org/home</loc></url></urlset>'
        allow=lambda u:u.startswith("https://example.org/")
        self.assertEqual(sitemap_entries(xml,allow),[(1,"https://example.org/gikai/gian.html")])
        self.assertFalse(sitemap_entries(b'<!DOCTYPE html>'+xml,allow))

    def test_table_submission_date(self):
        from agenda_evidence import recorded_tables
        p=dict(title="提出議案",url="https://example.org/bill/",tables=[
            [["提出年月日","議案番号","件名"],["令和5年6月1日","議案第3号","財産の取得について"]]])
        self.assertEqual(recorded_tables(p)["year"],2023)
        self.assertIsNone(recorded_tables(dict(p,title="令和6年提出議案")))
        p["tables"][0].append(["令和5年6月1日","議案第4号"])
        self.assertIsNone(recorded_tables(p))

    def test_archive_links(self):
        from discovery import archive_links
        import json
        from urllib.parse import urlsplit
        from pathlib import Path
        councils=json.loads(Path(__file__).with_name("councils.json").read_text())
        data=json.loads(Path(__file__).with_name("minutes_links.json").read_text())
        for c,links in data.items():
            hosts={urlsplit(u).netloc for u in councils[c]}
            self.assertEqual(archive_links(c,lambda u:urlsplit(u).scheme=="https" and urlsplit(u).netloc in hosts),links)
            self.assertFalse(archive_links(c,lambda u:False))


class RegisterTest(unittest.TestCase):
    def test_http_upgrade(self):
        from council_register import official_link
        base='https://town.example/'
        self.assertEqual(official_link(base,'http://town.example:80/files/\r\nx.pdf',lambda _:True),base+'files/x.pdf')
        for host in ['town.example.bad','sub.town.example','user@town.example','town.example:81']:
            self.assertFalse(official_link(base,'http://'+host+'/',lambda _:True))

    def test_split_category(self):
        from council_register import register
        text='令和6年6月第3回定例会議決結果議案第1号6/12試験県公園条例案第2号6/12試験県手数料条例案\f'
        header=['議案等番号','','件名','議決月日','表決方法','議決結果']
        rows=[header,['議案','第1号','試験県公園条例案','6/12','起立','可決'],
              [None,'第2号','試験県手数料条例案','6/12','起立','否決'],
              ['請願','第1号','試験県手数料条例案','6/12','起立','採択']]
        page=dict(method='text',pdf=True,text=text,rawOrder=text,grids=[rows],pageCount=1,url='https://town.example/x.pdf')
        ward=dict(name='試験県')
        self.assertEqual(register(page,ward)['rows'],[['議案第1号','試験県公園条例案',''],['議案第2号','試験県手数料条例案','']])
        self.assertIsNone(register(dict(page,label='令和5年議決結果'),ward))
        self.assertIsNone(register(dict(page,text=text[4:]),ward))
        self.assertIsNone(register(dict(page,grids=[[header,rows[2]]]),ward))

    def test_bands(self):
        from council_register import newsletter
        raw='2議会だより第1号令和7年第2回定例会を5月1日に開会。提案された議案。試験町公の施設に係る指定管理者の指定\f'
        words=[(80,100,'試験町公の施設に係る'),(66,101,'指定管理者の指定')]
        page=dict(rawOrder=raw,columns=[words],url='https://town.example/a.pdf')
        ward=dict(name='試験町')
        self.assertEqual(newsletter(page,ward)['year'],2025)
        words[1]=(66,210,words[1][2])
        self.assertIsNone(newsletter(page,ward))


class LedgerTests(unittest.TestCase):
    def page(self, sitting=1):
        text=(f"議案処理簿（令和８年{sitting}定）\n議案番号 件名 提出年月日 付託委員会 議決年月日 議決状況\n"
              "議案第１号 試験県学校条例の一部を 8.2.20 教育 8.3.19 原案可決\n"
              "  改正する条例案\n議案第２号 試験県一般会計補正予算 8.2.20 予算 8.3.19 否決\n"
              "（第１号）\n報告第１号 試験県公園条例案 8.2.20 報告のみ\f")
        return dict(method="text",pdf=True,pageCount=1,text=text,rawOrder=text,
                    url=f"https://example.org/{sitting}.pdf",label="提出議案一覧")

    def test_dual_order(self):
        from council_register import ledger
        p=self.page()
        w=dict(name="試験県")
        d=ledger(p,w)
        self.assertEqual(d["rows"],[["議案第1号","試験県学校条例の一部を改正する条例案",""],
                                     ["議案第2号","試験県一般会計補正予算(第1号)",""]])
        self.assertIsNone(ledger(dict(p,label="令和7年提出議案一覧"),w))
        self.assertIsNone(ledger(dict(p,rawOrder=p["text"].replace("8.2.20","8.2.31")),w))
        changed=p["text"].replace("学校","給食")
        self.assertEqual(ledger(dict(p,rawOrder=changed),w)["rows"],d["rows"][1:])

    def test_repeat_across_sittings(self):
        from council_register import integrate,ledger
        from unittest.mock import patch
        w=dict(name='試験県',code='01000',bills=[],sources=[])
        with patch("daily.sort_ward",lambda ward:ward):
            for n in (1,2,2):
                w=integrate(w,ledger(self.page(n),w),"2027-01-02")
        self.assertEqual(len(w["titleIndex"]),4)

    def test_minutes_need_quote(self):
        from council_register import plenary_minutes
        text="令和8年第3回試験町議会定例会会議録\n〇日程第1 議案第4号 試験町公園条例案\n"
        p=dict(pdf=True,method="text",pageCount=1,text=text+"\f",url="https://example.org/minutes")
        self.assertIsNone(plenary_minutes(p,dict(name="試験町")))
        p["text"]=text+"議案第4号「試験町公園条例案」\f"
        self.assertEqual(len(plenary_minutes(p,dict(name="試験町"))["rows"]),1)

    def test_submission_routes(self):
        self.assertLess(rank("提出案件一覧","",{2026}),rank("本会議","",{2026}))
        self.assertIsNone(rank("令和3年第1回定例会","",{2026}))


class PrefectureArchives(unittest.TestCase):
    def test_focus(self):
        from recovery import sparse
        self.assertTrue(sparse({"code":"02000"},100))
        self.assertFalse(sparse({"code":"02000"},101))
        self.assertFalse(sparse({"code":"02201"},10))

    def test_frontier(self):
        from frontier import Frontier
        import tempfile,os
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"GIKAI_FRONTIER":d}):
            allowed=lambda u:u.startswith("https://example.org/")
            q={u:(1,"議案","",1) for u in ["https://example.org/a","https://example.org/?token=x","https://other.org/a"]}
            Frontier("02000",allowed,100,{}).save(q,[{"url":"https://example.org/b"}],str)
            loaded={}
            self.assertTrue(Frontier("02000",allowed,101,loaded).recent)
            self.assertEqual(list(loaded),["https://example.org/a"])
            self.assertFalse(Frontier("02000",allowed,130,{}).recent)

    def test_dated_register(self):
        from annual_register import rows
        from frontier import reconcile
        w=dict(name="青森県",sources=[],bills=[])
        p=dict(url="https://example.org/a",title="青森県議会令和6年第1回定例会提出議案",
               tables=[[["議案番号","議案名"],["議案第1号","県道の路線の認定について"]]])
        self.assertEqual(rows(p,w)["year"],2024)
        self.assertEqual([r[-1] for r in reconcile(w,[p,p])],["review","repeat"])
        self.assertFalse(rows(dict(p,label="令和5年議案"),w))
        self.assertFalse(rows(dict(p,captions=["請願"]),w))
        self.assertFalse(rows(p,dict(name="別県")))

    def test_split_number_and_continuation(self):
        from annual_register import rows
        session="令和6年2月第3回定例会議決結果"
        title="試験県一般会計補正予算案"
        text=session+"第1号"+title+"第2号"+title+"\f"
        p=dict(pdf=True,url="https://example.org/a",method="text",pageCount=1,
               rawOrder=text,text=text,grids=[[["議案等番号","","件名"],
               ["議案(継続審査分)","第1号",title],["議案","第2号",title]]])
        self.assertEqual(rows(p,dict(name="試験県"))["rows"],[["議案第2号",title,""]])
        self.assertFalse(rows(dict(p,rawOrder=""),dict(name="試験県")))

    def test_single_heading(self):
        from annual_register import rows
        p=dict(url="https://example.org/a",title="試験県議会令和6年2月定例会",heading=["議案及び採決結果"],
               tables=[[["議案番号件名議決年月日議決の結果"],["第1号","県道の路線の認定について","令和6.2.28","可決"]]])
        self.assertEqual(rows(p,dict(name="試験県"))["rows"][0][-1],"")
        p["tables"][0][1][2]="令和5.2.28"
        self.assertFalse(rows(p,dict(name="試験県")))

    def test_embedded_session(self):
        from annual_register import rows
        h="令和6年12月定例会議員別の賛否の状況"
        t=[["議案番号","件名"],[h,h],["議案第1号","令和6年度試験県一般会計補正予算"]]
        p=dict(url="https://example.org/a",title="知事提出議案|試験県議会",tables=[t])
        self.assertEqual(rows(p,dict(name="試験県"))["year"],2024)
        self.assertFalse(rows(dict(p,more=True),dict(name="試験県")))
        self.assertFalse(rows(dict(p,tables=[t+t[1:]]),dict(name="試験県")))
