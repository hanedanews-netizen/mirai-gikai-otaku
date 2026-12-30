"""公開情報の範囲、出典の位置、議案単位での重複判定の回帰テスト。"""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import validate as evidence
else:
    import validate as evidence


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = evidence.load()
        cls.index = {(x["code"], x["date"], x["number"]): x for x in cls.rows}

    def get(self, code, number=None):
        return copy.deepcopy(next(x for x in self.rows
                                  if x["code"] == code and (not number or x["number"] == number)))

    def rejects(self, data, reason=None):
        with self.assertRaisesRegex(ValueError, reason or ".+"):
            evidence.validate(data)

    def test_public_set_and_results_remain_separate(self):
        self.assertGreaterEqual(len(self.rows), 27)
        expected = {
            ("11230", "2023-03-23", "議第5号"): "可決",
            ("11230", "2024-03-26", "議第9号"): "否決",
            ("11230", "2025-03-26", "議第11号"): "否決",
            ("24204", "2026-09", "発議第9号"): "可決",
            ("24204", "2026-09", "発議第14号"): "否決",
            ("24204", "2025-05", "発議第6号"): "可決",
            ("14130", "2026-10-13", "議案第120号"): "可決",
            ("14130", "2026-03-18", "議案第23号"): "否決",
            ("14130", "2024-10-11", "議案第124号"): "否決",
            ("14130", "2024-03-18", "議案第33号"): "可決",
        }
        self.assertEqual(expected, {key: self.index[key]["result"] for key in expected})
        rows = [self.index[k] for k in expected]
        self.assertEqual(len(evidence.validate(rows)), 10)
        self.assertEqual({x["code"] for x in rows if x["result"] == "可決"},
                         {"11230", "14130", "24204"})

    def test_proposer_is_not_the_voting_body(self):
        self.assertEqual(self.get("11212", "委員会提出議案第1号")["body"], "本会議")
        committee = self.get("08235", "認定第1号")
        self.assertEqual(committee["body"], "委員会")
        self.rejects([dict(committee, body="本会議")], "確認済み")

    def test_facility_bills_keep_distinct_numbers(self):
        ota = [x for x in self.rows if x["code"] == "13111" and x["date"] == "2026-12-07"]
        self.assertTrue({"第106号", "第113号", "第114号", "第117号", "第123号"} <= {x["number"] for x in ota})
        self.assertEqual(self.get("13107", "第43号")["kind"], "公共施設")

    def test_required_data_and_public_fields(self):
        row = self.get("06206")
        for key in row:
            with self.subTest(key=key):
                self.rejects([{k: v for k, v in row.items() if k != key}])
        for changes in [
            {"result": "採否未確認"}, {"body": "不明"}, {"name": "別の市"},
            {"kind": "参考"}, {"date": "2025-02-29"}, {"date": "2025-13"},
            {"date": "2025/3/1"}, {"date": None}, {"code": 6206}, {"code": "6206"},
            {"code": "０６２０６"}, {"number": "議会案第０１号"}, {"target": ""},
            {"summary": "採否未確認"}, {"summary": "要確認"}, {"summary": "<b>可決</b>"},
            {"summary": "記録\n続き"}, {"summary": " "}, {"extra": True}, {"sources": []}, {"sources": {"url": "x"}}
        ]:
            with self.subTest(keys=list(changes)):
                self.rejects([dict(row, **changes)])
        for bad in [None, [], {}, [None], [1], [[]]]:
            self.rejects(bad)

    def test_duplicate_votes(self):
        row = self.get("11230", "議第5号")
        for other in [
            row,
            dict(row, sources=row["sources"][1:]),
            dict(row, summary="別の説明。", result="否決"),
            dict(row, date=row["date"][:7]),
        ]:
            self.rejects([row, other], "重複")
            self.rejects([other, row], "重複")
        self.rejects([dict(row, sources=row["sources"] * 2)], "重複")

    def test_sources_and_positions(self):
        row = self.get("11212")
        first = row["sources"][0]
        url = first["url"]
        for url2 in [
            None, "javascript:void(0)", "https://example.org/doc.pdf#page=2",
            url.split("#")[0], url.replace("page=2", "page=3"),
            url.replace("https://", "http://"), url.replace("https://", "https://x@"),
            url.replace(".lg.jp/", ".lg.jp.example.org/"), url.replace("uploaded/", "%2e%2e/"),
            url.replace("uploaded/", "bad\\path/"), url.replace("#", "?sid=secret#"),
        ]:
            with self.subTest(url=url2):
                self.rejects([dict(row, sources=[dict(first, url=url2)])])
        for bad in [dict(first, locator=""), dict(first, locator="3頁"), dict(first, extra="x")]:
            self.rejects([dict(row, sources=[bad])])
        video = self.get("06206")
        video["sources"][0]["locator"] = "閉会日の録画"
        self.rejects([video], "時刻")

    def test_no_unreviewed_changes(self):
        row = self.get("08227")
        self.rejects([dict(row, summary="説明を変更した。")], "確認済み")
        self.rejects([dict(row, result="否決", summary="原案どおり可決した。")], "結果と説明")
        self.rejects([dict(row, result="否決", summary="付帯決議案の審議結果。")], "確認済み")
        self.rejects([dict(row, date="2026-03-22")], "確認済み")
        self.rejects([dict(row, number="議員提出議案第8号")], "確認済み")
        self.assertEqual(evidence.validate([dict(reversed(list(row.items())))]), [row])

    def test_duplicate_object_key_and_cli(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            p = Path(tmp) / "case.json"
            p.write_text('[{"code":"12345","code":"01234"}]', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "重複"):
                evidence.load(p)
            original = evidence.REGISTER.read_bytes()
            row = dict(self.get("06206"), summary="異なる説明。")
            p.write_text(json.dumps([row]), encoding="utf-8")
            with patch("sys.argv", ["validate", str(p)]), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(evidence.main(), 1)
            with patch("sys.argv", ["validate", "--review-diff", str(p)]), contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(evidence.main(), 0)
                self.assertIn("06206", output.getvalue())
            self.assertEqual(original, evidence.REGISTER.read_bytes())


if __name__ == "__main__":
    unittest.main()
