"""名簿・出典・集計の整合性と、異常時の終了状態を確認する。"""
from collections import defaultdict
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

if __package__:
    from . import check
else:
    import check


class TopicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = check.HERE / "finance"
        cls.data = check.read(folder / "finance.json")
        cls.sources = check.metadata(folder)

    def test_full_check_without_site_packages(self):
        run = subprocess.run([sys.executable, "-B", "-S", "topics/check.py"],
                             cwd=check.HERE.parent, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("1,788団体", run.stdout)
        self.assertIn(f"{len(check.validate.load())}件", run.stdout)

    def test_variants(self):
        self.assertEqual(check.name("鰺ヶ沢町"), check.name("鰺ケ沢町"))
        self.assertEqual(check.name("梼原町"), check.name("檮原町"))
        self.assertNotEqual(check.name("府中市"), check.name("府中町"))

    def test_amount_or_reference_error(self):
        row = self.data["13101"]["2024"]
        for bad in ({"fee": -1}, {"total": 0}, {"population": 0}, {"fee": True},
                    {"feeSource": self.data["13101"]["2023"]["feeSource"]},
                    {"populationCell": "Q1"}, {"feeCell": "O300"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check.annual("13101", "2024", dict(row, **bad), "都市別", self.sources, defaultdict(set))

    def test_duplicate_source_cell(self):
        cells = defaultdict(set)
        row = self.data["01000"]["2023"]
        check.annual("01000", "2023", row, "都道府県別", self.sources, cells)
        with self.assertRaises(ValueError):
            check.annual("01000", "2023", row, "都道府県別", self.sources, cells)

    def test_changed_hash_or_units_exits_nonzero(self):
        # 実データには触れず、複製した検証対象で異常系を実行する。
        with tempfile.TemporaryDirectory(dir=check.HERE) as area:
            site = Path(area)
            root = site / "topics"
            folder = root / "finance"
            folder.mkdir(parents=True)
            for file in ("regions.json", "councils.json"):
                shutil.copyfile(check.HERE.parent / file, site / file)
            shutil.copyfile(check.HERE / "check.py", root / "check.py")
            shutil.copytree(check.HERE / "evidence", root / "evidence")
            for file in ("finance.json", "sources.json", "manifest.json", "validation.json"):
                shutil.copyfile(check.HERE / "finance" / file, folder / file)
            for field, bad, clue in (("sha256", {"finance.json": "0" * 64}, "SHA-256"),
                                      ("units", {"fee": "円"}, "単位")):
                report = check.read(check.HERE / "finance" / "validation.json")
                report[field] = bad
                (folder / "validation.json").write_text(json.dumps(report), encoding="utf-8")
                run = subprocess.run([sys.executable, "-B", "-S", "topics/check.py"],
                                     cwd=site, capture_output=True, text=True)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn(clue, run.stderr)


if __name__ == "__main__":
    unittest.main()
