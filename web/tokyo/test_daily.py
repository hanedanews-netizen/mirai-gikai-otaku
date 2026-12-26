import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import refresh
from order import ROOT, sort_ward


class DailyTests(unittest.TestCase):
    def test_failed_extraction_keeps_prior_fingerprint_and_date(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(refresh, "ROOT", Path(temp)):
            base = Path(temp)
            code = "13101"
            (base/code).mkdir()
            path = base/code/"ward.json"
            w = json.loads((ROOT/code/"ward.json").read_text())
            url = w["sources"][0]["url"]
            refresh.save(path, w)
            refresh.save(base/"councils.json", {code:[w["url"]]})
            refresh.save(base/"fingerprints.json", {"old":"unchanged"})
            refresh.save(base/(code+".json"), dict(code=code, checked="2099-01-01",
                pages=[dict(url=url,pdf=True,digest="new")], errors=[[url,"OCR error"]]))
            refresh.update(base)
            self.assertEqual(w,json.loads(path.read_text()))
            self.assertEqual(json.loads((base/"fingerprints.json").read_text()),{"old":"unchanged"})
            self.assertIn(code,json.loads((base/"review.json").read_text()))

    def test_pending_requires_official_source(self):
        w = json.loads((ROOT/"13123/ward.json").read_text())
        b = copy.deepcopy(w["bills"][0])
        b.update(status="preparing", verified="2026-12-26", evidence="https://example.org/")
        w["bills"].append(b)
        with self.assertRaises(ValueError):
            sort_ward(w)

    def test_archive_is_stable(self):
        files = list(ROOT.glob("[0-9][0-9][0-9][0-9][0-9]/ward.json"))
        self.assertEqual(len(files),316)
        seeds = json.loads((ROOT/"councils.json").read_text())
        self.assertEqual({p.parent.name for p in files}, set(seeds))
        self.assertEqual([sum(c.startswith(p) for c in seeds) for p in sorted(json.loads((ROOT/"regions.json").read_text()))], [44,25,35,63,54,62,33])
        for path in files:
            w = json.loads(path.read_text())
            self.assertEqual(w["code"],path.parent.name)
            self.assertIn(w["url"], seeds[w["code"]])
            self.assertEqual(sort_ward(copy.deepcopy(w)),w)

if __name__=="__main__":
    unittest.main()
