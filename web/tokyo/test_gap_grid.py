import unittest

from gap_grid import extract


class GridTest(unittest.TestCase):
    ward = {"name": "青空町"}
    header = "令和7年第3回青空町議会定例会議決結果\n議案番号 件名 議決日 結果\n"
    n = "議案第18号"
    name = "青空町庁舎条例の一部を改正する条例"
    day = "令和7年9月25日"
    grid = [[["議案番号", "件名", "議決日", "結果"], [n, name, day, "否決"]]]

    def page(self, layout, raw=None, **kw):
        p = dict(url="https://example.jp/docs.pdf", method="text", pdf=True, pageCount=1,
                 text=self.header + layout + "\f", rawOrder=self.header + (raw or layout) + "\f")
        p.update(kw)
        return p

    def test_wrapped_name(self):
        layout = self.name[:8] + "\n" + self.n + self.day + "否決\n" + self.name[8:]
        raw = self.n + self.name + self.day + "否決"
        p = self.page(layout, raw)
        self.assertEqual(extract(p, self.ward)["rows"], [[self.n, self.name, ""]])
        p["text"] = p["text"].replace("庁舎", "庁内")
        self.assertIsNone(extract(p, self.ward))

    def test_grid_layout(self):
        p = self.page(self.n + self.name + self.day + "否決",
                      self.n+self.day+"否決\n"+self.name, grids=self.grid)
        self.assertEqual(extract(p, self.ward)["rows"], [[self.n, self.name, ""]])
        p["rawOrder"] = p["rawOrder"].replace("庁舎", "庁内")
        self.assertIsNone(extract(p, self.ward))

    def test_ambiguous_number_wrong_year_and_owner(self):
        body = self.n + self.name + self.day + "否決"
        for kw in ({"pageCount":2}, {"method":"ocr-consensus"}, {"label":"令和6年"},
                   {"label":"未定稿"}, {"more":True}, {"rawOrder":"***\f"}):
            self.assertIsNone(extract(self.page(body, **kw), self.ward))
        self.assertIsNone(extract(self.page(body), {"name":"若葉町"}))
        self.assertIsNone(extract(self.page(body.replace("令和7年","令和6年")), self.ward))

    def test_register(self):
        self.header = "令和7年青空町議会 付議事件一覧\n"
        p = self.page(self.n + self.name + "\n承認第2号承認について")
        self.assertEqual(extract(p, self.ward)["rows"], [[self.n, self.name, ""]])
        self.assertIsNone(extract(self.page(self.n + self.name), self.ward))

    def test_fiscal_year_is_not_a_meeting_year(self):
        self.header = "令和7年度青空町議会定例会議決結果\n"
        p = self.page(self.n + self.name + "9月25日可決")
        self.assertIsNone(extract(p, self.ward))

    def test_vertical_number(self):
        raw = self.n + self.name + self.day + "否決"
        layout = "議案" + self.name[:4] + self.day + "否決\n第18号" + self.name[4:]
        p = self.page(layout, raw)
        self.assertEqual(extract(p, self.ward)["rows"], [[self.n, self.name, ""]])
        p["text"] = p["text"].replace("第18号", "第19号")
        self.assertIsNone(extract(p, self.ward))

    def test_year_in_report_is_not_a_session_date(self):
        self.header = "青空町議会12月定例会\n議案番号 件名 議決結果\n市認第2号 令和6年9月定例会について\n"
        p = self.page(self.n + self.name + "12月25日可決")
        self.assertIsNone(extract(p, self.ward))

    def test_dated_grid_without_session_year(self):
        self.header = "青空町議会9月定例会 議決結果\n議案番号 件名 議決日 結果\n"
        p = self.page(self.n + self.name + self.day + "否決", grids=self.grid)
        self.assertEqual(extract(p,self.ward)["year"], 2025)
