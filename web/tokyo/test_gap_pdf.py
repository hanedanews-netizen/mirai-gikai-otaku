import unittest

from gap_pdf import extract


class AgendaPDF(unittest.TestCase):
    header = "令和７年第２回桜市議会定例会"
    number = "議案第12号"
    name = "令和6年度桜市一般会計補正予算(第4号)"
    ward = {"name": "桜市"}
    table = "議決結果 議案番号 件名 議決日 採決結果\n"

    def page(self, body, **changes):
        text = self.header + "\n" + body + "\f"
        data = dict(text=text, rawOrder=text, pdf=True, method="text", pageCount=1,
                    label="定例会", url="https://example.jp/file.pdf")
        data.update(changes)
        return data

    def check(self, p, n=None):
        d = extract(p, self.ward)
        self.assertEqual(d["year"], 2025)
        self.assertEqual(d["url"], p["url"])
        self.assertEqual(d["rows"], [[n or self.number, self.name, ""]])

    def test_order_and_date_columns(self):
        for end in ("3月9日原案可決", "原案可決令和7年3月9日", "R7.3.9否決",
                    "3月6日3月9日原案可決全員賛成○○○○欠", "否決○○○"):
            self.check(self.page(self.table + self.number + self.name + end))

    def test_order_and_reversed_number(self):
        self.check(self.page("議事日程\n日程第2." + self.number + self.name + "\n第3 閉会"))
        self.check(self.page("議事日程\n日程第2." + self.name + "\n(" + self.number + ")"))

    def test_index_agrees_with_body(self):
        number = "第2号議案"
        self.check(self.page("目次\n" + number + self.name + "・・・・・・3\n" + number
                             + "\n" + self.name, rawOrder=""), number)
        self.assertIsNone(extract(self.page("目次\n" + number + self.name + "・・・・・・3"),
                                  self.ward))

    def test_reject_conflicts(self):
        body = self.table + self.number + self.name + "3月9日可決"
        for bad in (dict(label="令和6年定例会"), dict(label="臨時会委員会審査"),
                    dict(method="ocr-consensus"), dict(pageCount=2),
                    dict(rawOrder="差替え\f"), dict(rawOrder="�\f"),
                    dict(rawOrder="未完"), dict(more=True)):
            self.assertIsNone(extract(self.page(body, **bad), self.ward), bad)
        for suffix in ("R6.3.9可決", "2月30日可決", "令和6年3月9日可決", "について未完", "審議中"):
            self.assertIsNone(extract(self.page(self.table + self.number + self.name + suffix),
                                      self.ward))
        self.assertIsNone(extract(self.page(body), {"name": "梅市"}))
        self.assertIsNone(extract(self.page(body+"\n"+self.number+"桜市子育て条例3月9日可決"),
                                  self.ward))

    def test_reject_fiscal_year_only_and_wrong_owner(self):
        body = self.table + self.number + self.name + "3月9日原案可決"
        for hdr in ("令和7年度桜市議会定例会", "令和7年第2回梅市議会定例会",
                    "令和7年桜市広域連合議会", "令和7年桜市模擬議会"):
            self.header = hdr
            self.assertIsNone(extract(self.page(body), self.ward), hdr)

    def test_reject_continuation_or_incomplete_item(self):
        body = "議事日程\n日程第２ " + self.number + self.name
        for suffix in ("\nの変更について", "\n（委員会継続）", "続く", "・議案第13号桜市手数料条例"):
            self.assertIsNone(extract(self.page(body+suffix), self.ward))

    def test_continuation_requires_both_end_and_order_agreement(self):
        body = "議事日程\n日程第２ " + self.number + self.name[:9] + "\n" + self.name[9:] + "\n第3 閉会"
        self.check(self.page(body))
        self.assertIsNone(extract(self.page(body, rawOrder=body.replace("第4号", "第5号") + "\f"),
                                  self.ward))

    def test_conflicting_rows_and_repeated_text(self):
        row = self.number + self.name + "3月9日可決"
        self.check(self.page(self.table + row + "\n" + row))
        self.assertIsNone(extract(self.page(self.table + row, rawOrder=row.replace("可決", "否決") + "\f"),
                                  self.ward))

    def test_wrong_calendar_and_other_body(self):
        row = self.number + self.name + "3月9日可決"
        self.assertIsNone(extract(self.page(self.table + row + "\n令和6年第1回桜市議会臨時会"),
                                  self.ward))
        self.header = "梅市議会会議録\n令和7年3月定例会"
        self.assertIsNone(extract(self.page(self.table + row), self.ward))
