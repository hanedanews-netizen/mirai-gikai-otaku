"""標準ライブラリで実行する公開データ検証。"""
from copy import deepcopy
import json
import unittest
if __package__:
    from . import check, collect
else:
    import check
    import collect


class DonationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = check.load()
        cls.meta = json.loads((check.HERE / "sources.json").read_bytes())

    def test_national_scope(self):
        self.assertEqual(len(self.rows), 1788)
        self.assertEqual(sum(x["deduction"] is not None for x in self.rows.values()), 1741)
        self.assertEqual(sum(x["proxy"] > 0 for x in self.rows.values()), 69)

    def test_tokyo_and_zero(self):
        self.assertIsNone(self.rows["13000"]["deduction"])
        self.assertEqual(self.rows["13000"]["received"], 29193932)
        self.assertEqual(self.rows["13382"]["deduction"], 0)
        self.assertEqual(self.rows["20207"]["received"], 0)

    def test_ota(self):
        self.assertEqual(self.rows["13111"], dict(received=227972178, cost=68743416,
                         portal=30882881, proxy=0, deduction=7132585526, row=664, taxRow=668))

    def test_rounding(self):
        self.assertEqual(collect.yen(190619189.5), 190619190)
        self.assertEqual(collect.yen(0.5), 1)
        self.assertEqual(collect.yen(2.49), 2)
        for bad in (None, -1, True, "－"):
            with self.assertRaises(ValueError):
                collect.yen(bad)

    def test_codes(self):
        self.assertEqual(collect.code(11002), "01100")
        self.assertEqual(collect.code("010006"), "01000")
        with self.assertRaises(ValueError):
            collect.code(11003)

    def test_invalid_records(self):
        for key, value in (("row", 78), ("taxRow", None), ("portal", 80000000),
                           ("proxy", 250000000), ("deduction", -1), ("cost", None)):
            bad = dict(self.rows)
            bad["13111"] = dict(bad["13111"], **{key:value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                check.validate(bad, self.meta)

    def test_changed_source(self):
        for key, value in (("unit", "千円"), ("sha256", "0"*64), ("fiscalYear", 2027), ("columns", {})):
            bad = deepcopy(self.meta)
            bad["tax"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check.validate(self.rows, bad)


if __name__ == "__main__":
    unittest.main()
