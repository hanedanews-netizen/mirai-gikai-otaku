import unittest
from daily import batch, CODES
from integrity import parse_html, split_sessions, table_session, validate


class IntegrityTests(unittest.TestCase):
    def test_japanese_encodings(self):
        for encoding in ("utf-8", "cp932"):
            meta = "Shift_JIS" if encoding == "cp932" else encoding
            body = f'<meta charset="{meta}"><p>工事（Ⅱ期）</p>'.encode(encoding)
            self.assertEqual(parse_html(body).p.text, "工事（Ⅱ期）")
        with self.assertRaises(ValueError):
            parse_html("<p>第�号</p>".encode())

    def test_table_evidence(self):
        soup = parse_html(("<p>令和6年第2回臨時会における議案</p><table></table>"
                           "<table></table>").encode())
        self.assertEqual(table_session(soup.table), "令和6年第2回臨時会")
        self.assertEqual(table_session(soup.select("table")[1]), "")

    def test_split_and_conflicts(self):
        code = next(iter(CODES))
        pages = [dict(url=u) for u in CODES[code]]
        raw = dict(code=code, pages=pages, errors=[], remaining=False)
        page = pages[0]
        page.update(title="議案一覧", table_sessions=["令和6年第1回定例会","令和7年第1回定例会"],
                    tables=[[["議案番号","件名","議決結果"],["第1号","予算条例の制定について",f"令和{n}年3月2日可決"]] for n in (6,7)])
        docs = batch(raw, code)
        self.assertEqual([d["year"] for d in docs], [2024,2025])
        self.assertNotEqual(docs[0]["url"], docs[1]["url"])
        page["tables"][0][1][2] = "令和7年3月2日可決"
        for titles in (True,False):
            with self.assertRaises(ValueError):
                batch(raw,code,titles_only=titles)
        page["table_sessions"][1] = ""
        with self.assertRaises(ValueError):
            split_sessions(page)

    def test_archive_year_and_carryover(self):
        bill = dict(source="src",year=2025,result="令和6年12月1日可決",session="一覧")
        w = dict(sources=[dict(url="src",year=2025)],bills=[bill])
        with self.assertRaises(ValueError):
            validate(w)
        bill.update(session="令和7年第4回定例会",result="令和8年3月2日可決")
        validate(w)
        bill.update(result="�")
        with self.assertRaises(ValueError):
            validate(w)

    def test_separate_decision_date(self):
        code = next(iter(CODES))
        pages = [dict(url=u) for u in CODES[code]]
        pages[0].update(title="令和6年第1回定例会議案一覧",
                        tables=[[["議案番号","件名","議決年月日","議決結果"],
                                 ["第1号","予算条例の制定について","令和5年3月2日","可決"]]])
        raw = dict(code=code, pages=pages, errors=[], remaining=False)
        for mode in (True, False):
            with self.assertRaisesRegex(ValueError, "decision year conflict"):
                batch(raw, code, titles_only=mode)

    def test_qualified_headings(self):
        for qualifier in ("委員会審査結果", "速報", "全3件"):
            html = f"<h3>令和6年第1回定例会 {qualifier}</h3><table></table>"
            with self.assertRaises(ValueError):
                table_session(parse_html(html.encode()).table)

    def test_same_title_in_different_sessions(self):
        from integrity import covered_candidates
        bill = dict(source="src",name="条例",number="第1号")
        a = dict(bill,source="pdf")
        w = dict(sources=[dict(url=u,year=2025,title="令和7年第4回定例会議案一覧") for u in ("src","pdf")],
                 bills=[bill],titleIndex=[a])
        self.assertEqual(covered_candidates(w),[a])
        w["sources"][1]["title"]="令和7年第1回定例会"
        self.assertEqual(covered_candidates(w),[])
