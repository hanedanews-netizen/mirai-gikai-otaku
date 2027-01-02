"""Offline tests with Python's standard library."""
import unittest
import xml.etree.ElementTree as ET

if __package__:
    from . import build, check
else:
    import build
    import check


class PopulationTests(unittest.TestCase):
    def setUp(self):
        self.data = check.read(check.HERE / "data.json")
        self.ham = check.read(check.HERE / "hamadori.json")

    def test_release(self):
        summary = check.check()
        self.assertEqual(summary["councils"], 1788)
        self.assertEqual(summary["individual"], 1775)
        self.assertEqual(summary["municipalities"], 1728)
        self.assertEqual(summary["fewerYoungAndMoreOlder2040"], 1195)
        self.assertEqual(summary["fewerYoungAndMoreOlder2050"], 933)

    def test_province_designated_city_wards_and_tokyo(self):
        self.assertEqual(self.data["01000"]["total"], [5224614, 4319217, 3820016])
        self.assertEqual(self.data["01100"]["row"], 7)
        self.assertNotIn("01101", self.data)
        self.assertTrue(all(str(n) in self.data for n in range(13101, 13124)))

    def test_regional_exception_not_allocated_or_zero(self):
        self.assertEqual(self.ham["total"], [452508, 355253, 307228])
        self.assertEqual(self.ham["young"], [49550, 31679, 26283])
        self.assertEqual(self.ham["older"], [72736, 86281, 84301])
        self.assertNotIn(self.ham["code"], self.data)
        self.assertTrue(all(self.data[c] is None for c in check.HAMADORI))
        self.data["07204"] = 0
        with self.assertRaises(ValueError):
            check.verify(self.data, self.ham)

    def test_missing_roster_member(self):
        with self.assertRaises(ValueError):
            check.verify(self.data, self.ham, set(self.data) - {"13101"})

    def test_age_groups_must_be_disjoint(self):
        self.data["13101"]["young"][1] = self.data["13101"]["total"][1]
        with self.assertRaisesRegex(ValueError, "年齢区分"):
            check.verify(self.data, self.ham)

    def test_do_not_accept_local_swaps_even_if_sum_matches(self):
        self.data["13101"], self.data["13102"] = self.data["13102"], self.data["13101"]
        with self.assertRaisesRegex(ValueError, "検証済み版"):
            check.verify(self.data, self.ham)

    def test_no_duplicate_row(self):
        self.data["13101"]["row"] = self.data["13102"]["row"]
        with self.assertRaisesRegex(ValueError, "原表行"):
            check.verify(self.data, self.ham)

    def test_provincial_reconciliation_includes_hamadori_once(self):
        self.ham["total"][1] += 1
        with self.assertRaisesRegex(ValueError, "07000 total 2040"):
            check.verify(self.data, self.ham)

    def test_no_index_columns(self):
        meta = check.read(check.HERE / "sources.json")
        meta["total"]["columns"][2] = "R"
        with self.assertRaisesRegex(ValueError, "原表列"):
            check.check_sources(meta)

    def test_skip_ruby_reading(self):
        f = ET.fromstring(f'<si xmlns="{build.NS[1:-1]}"><r><t>総</t></r><r><t>人口</t></r>'
                          '<rPh sb="0" eb="3"><t>ソウジンコウ</t></rPh></si>')
        self.assertEqual(build.texts(f), "総人口")

    def test_handoff_comparison(self):
        ref = {"00001": dict(id="00001", n="町", pref="県", p0ref=7,
                            p0=[8, 7, 6], p1=[2, 2, 1], p4=[1, 2, 3])}
        actual = {"00001": dict(row=7, total=[8, 7, 6], young=[2, 2, 1], older=[1, 2, 3])}
        names = {"00001": ("県", "町")}
        self.assertEqual(build.compare_handoff(ref, actual, names), 9)
        ref["00001"]["p4"][1] += 1
        with self.assertRaisesRegex(ValueError, "older"):
            build.compare_handoff(ref, actual, names)


if __name__ == "__main__":
    unittest.main()
