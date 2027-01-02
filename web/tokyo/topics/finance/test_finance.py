"""Run in this directory with python -m unittest -v. No network requests."""
import copy
from datetime import datetime
import json
import unittest

import finance as f


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


ROOT = f.HERE


class InputTests(unittest.TestCase):
    def test_municipal_codes_and_check_digit(self):
        self.assertEqual(f.municipal_id("011002", "札幌市", f.CITY, "北海道"), ("01100", "市"))
        self.assertEqual(f.municipal_id("012131", "苫小牧市", f.CITY, "北海道"), ("01213", "市"))
        self.assertEqual(f.municipal_id("131016", "千代田区", f.CITY, "東京都"), ("13101", "特別区"))
        for bad in ("11002", "011003", "000000", "", "札幌市"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                f.municipal_id(bad, "札幌市", f.CITY, "北海道")

    def test_wrong_prefecture_or_scope(self):
        with self.assertRaises(ValueError):
            f.municipal_id("011002", "札幌市", f.CITY, "青森県")
        with self.assertRaises(ValueError):
            f.municipal_id("011002", "札幌市", f.TOWN, "北海道")

    def test_abnormal_quantities(self):
        self.assertEqual(f.number(0, "Q1"), 0)
        for raw in (None, "－", "―", "", " ", "…"):
            self.assertIsNone(f.number(raw, "Q1"))
        for raw in (True, 4.2, "123千円"):
            with self.assertRaises(ValueError):
                f.number(raw, "Q1")

    def test_wrong_index_year_or_book(self):
        index = "令和5年度 市町村別決算状況調 /main_content/000999902.xlsx".encode("cp932")
        f.check_index(index, "000999902")
        for other in ("001061671", "000999900", "000994261"):
            with self.assertRaises(ValueError):
                f.check_index(index, other)

    def test_column_identity(self):
        grid = [[None] * 49 for _ in range(15)]
        grid[7][14] = "(1)都市別 ア概況"
        grid[8][48] = "(単位 千円)"
        grid[9][14:17] = ["団体\nコード", "団体名", "住民基本台帳\n登載人口"]
        grid[9][40] = "歳出総額"
        grid[13][16] = "(令7.1.1現在)"
        grid[14][16] = "(人)"
        uid = "001061669"
        f.headers(grid, f.MANIFEST[uid], uid)
        for r, col, val in ((9, 16, "国勢調査人口"), (13, 16, "(令6.1.1現在)"),
                            (8, 48, "(単位 円)"), (9, 40, "歳入総額")):
            bad = copy.deepcopy(grid)
            bad[r][col] = val
            with self.assertRaises(ValueError):
                f.headers(bad, f.MANIFEST[uid], uid)

    def test_prevents_missing_data_and_wrong_join(self):
        fee = dict(name="様似町", type="町", fee=72701, feeSource="001061676",
                   feeCell="Q129", _sum=5958098)
        info = dict(name="様似町", type="町", total=5958098, totalSource="001061674",
                    totalCell="AO129", population=3777, populationCell="Q129")
        self.assertEqual(f.join_rows("01608", fee, info)["population"], 3777)
        for k, v in (("total", 1), ("total", None), ("population", None),
                     ("population", 0), ("name", "別の町")):
            with self.subTest(k=k, val=v), self.assertRaises(ValueError):
                f.join_rows("01608", fee, dict(info, **{k: v}))
        for val in (None, -1, 5958099):
            with self.assertRaises(ValueError):
                f.join_rows("01608", dict(fee, fee=val), info)


class OutputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = read(ROOT / "finance.json")
        cls.sources = read(ROOT / "sources.json")
        cls.report = read(ROOT / "validation.json")

    def test_population_basis_and_references(self):
        self.assertEqual(len(self.rows), 1788)
        self.assertEqual(len(self.sources), 12)
        for code, rec in self.rows.items():
            self.assertRegex(code, r"^[0-9]{5}$")
            for y in f.YEARS:
                row = rec[y]
                for item in ("fee", "total"):
                    meta = self.sources[row[item + "Source"]]
                    self.assertEqual(meta["year"], int(y))
                    self.assertEqual(meta["amountUnit"], "千円")
                    self.assertRegex(row[item + "Cell"], r"^[A-Z]+[1-9][0-9]*$")
                    self.assertLessEqual(0, row["fee"])
                    self.assertLessEqual(row["fee"], row["total"])
                if rec["type"] == "都道府県":
                    self.assertIsNone(row["population"])
                    self.assertIsNone(row["populationCell"])
                    self.assertEqual(self.sources[row["checkSource"]]["table"], "決算状況")
                else:
                    self.assertGreater(row["population"], 0)
                    self.assertEqual(meta["populationAsOf"], f"{int(y) + 1}-01-01")
                    self.assertEqual(meta["populationUnit"], "人")
                    self.assertEqual(row["populationCell"], row["totalCell"].replace("AO", "Q"))

    def test_boundary_and_cross_section(self):
        self.assertEqual(self.rows["01000"]["2024"]["fee"], 3283834)
        self.assertEqual(self.rows["01608"]["2023"]["feeCell"], "Q129")
        self.assertEqual(self.rows["13101"]["2024"]["population"], 68835)
        self.assertEqual(self.rows["14100"]["2023"]["total"], 1957930068)
        self.assertEqual(self.rows["47382"]["2024"]["fee"], 57252)

    def test_fingerprints(self):
        for name, sha in self.report["sha256"].items():
            self.assertEqual(f.digest((ROOT / name).read_bytes()), sha)
        for uid, meta in self.sources.items():
            self.assertEqual(f.MANIFEST[uid]["sha256"], meta["sha256"])
            self.assertEqual((meta["index"], meta["url"]), f.urls(uid)[:2])
            if meta["retrievedAt"]:
                self.assertIsNotNone(datetime.fromisoformat(meta["retrievedAt"]).tzinfo)

    def test_prefecture_cross_check(self):
        row = self.rows["01000"]["2024"]
        fee = dict(name="北海道", type="都道府県", _sum=row["total"], **row)
        info = dict(name="北海道", type="都道府県", total=row["total"],
                    totalCell=row["checkCell"], totalSource=row["checkSource"],
                    population=None, populationCell=None)
        self.assertEqual(f.join_rows("01000", fee, info), row)
        with self.assertRaises(ValueError):
            f.join_rows("01000", dict(fee, total=row["total"] + 1), info)

    def test_catches_cell_changes(self):
        altered = copy.deepcopy(self.rows)
        altered["13101"]["2023"]["feeCell"] = "Q301"
        with self.assertRaisesRegex(ValueError, "出典セル"):
            f.check_public_data(altered, self.sources)

    def test_source_identity_independent_of_access_time(self):
        changed = copy.deepcopy(self.sources)
        changed["000994147"]["retrievedAt"] = None
        f.check_public_data(self.rows, changed)
        changed["000994147"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "sha256"):
            f.check_public_data(self.rows, changed)


if __name__ == "__main__":
    unittest.main()
