"""Offline checks for the automatically updated two-fiscal-year view."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import annual as module


ROOT = Path(__file__).resolve().parent


class TestAnnual(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads((ROOT / "annual.json").read_bytes())
        cls.registry = json.loads((ROOT / "finance.json").read_bytes())
        cls.fy = cls.doc["years"][-1]

    def modified(self, change):
        other = deepcopy(self.doc)
        change(other)
        other["sha256"] = module.digest(module.encode([other["finance"], other["sources"]]))
        return other

    def test_complete_snapshot(self):
        self.assertEqual(module.validate(self.doc, self.registry), int(self.fy))
        for year in self.doc["years"]:
            pop = [sum(r[year]["population"] for c, r in self.doc["finance"].items()
                       if c.endswith("000") == pref) for pref in (False, True)]
            self.assertEqual(pop[0], pop[1])
            if year == "2025":
                self.assertEqual(pop[0], 123767642)
                hokkaido = self.doc["finance"]["01000"][year]
                sapporo = self.doc["finance"]["01100"][year]
                self.assertEqual((hokkaido["fee"], hokkaido["total"], hokkaido["population"]),
                                 (3277926, 2827196529, 4996492))
                self.assertEqual((sapporo["fee"], sapporo["total"], sapporo["population"]),
                                 (1821437, 1249758280, 1954588))

    def test_invalid_url(self):
        other = self.modified(lambda d: next(iter(d["sources"].values())).update(url="https://invalid.example/"))
        with self.assertRaisesRegex(ValueError, "invalid source"):
            module.validate(other, self.registry)

    def test_ambiguous_entries(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            module.one({"07": {"a", "b"}}, r"0?7")

    def test_changed_amount_not_published(self):
        amount = self.doc["finance"]["01100"][self.fy]["fee"]
        other = self.modified(lambda d: d["finance"]["01100"][self.fy].update(fee=amount + 1))
        with self.assertRaisesRegex(ValueError, "changed previously verified value"):
            module.refresh(self.doc, other, self.registry)

    def test_population_cross_check(self):
        other = self.modified(lambda d: d["finance"]["01000"][self.fy].update(population=1))
        with self.assertRaisesRegex(ValueError, "population mismatch"):
            module.validate(other, self.registry)

    def test_missing_council(self):
        other = self.modified(lambda d: d["finance"].pop("01100"))
        with self.assertRaisesRegex(ValueError, "national registry"):
            module.validate(other, self.registry)

    def test_retrieval_time_only(self):
        other = self.modified(lambda d: next(iter(d["sources"].values())).update(
            retrievedAt="2026-12-30T23:59:59+09:00"))
        self.assertIs(module.refresh(self.doc, other, self.registry), self.doc)

    def test_local_change(self):
        other = deepcopy(self.doc)
        other["finance"]["01100"][self.fy]["fee"] = 0
        with self.assertRaisesRegex(ValueError, "checksum"):
            module.validate(other, self.registry)

    def test_name_matching(self):
        self.assertEqual(module.city_name("檮原町"), module.city_name("梼原町"))
        self.assertEqual(module.city_name("鶴ヶ島市"), module.city_name("鶴ケ島市"))
        self.assertEqual(module.city_name("須惠町"), module.city_name("須恵町"))
        self.assertEqual(module.checked_code("01100"), "011002")


if __name__ == "__main__":
    unittest.main()
