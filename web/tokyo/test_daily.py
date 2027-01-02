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

    def test_dates_within_a_session(self):
        w = json.loads((ROOT/"14100/ward.json").read_text())
        w["bills"] = []
        w["titleIndex"] = []
        w["sources"] = [dict(year=year,title=f"第4回定例会(12月{day}日議決)",
                             sequence=120,url=w["url"]+str(year)+str(day))
                        for year,day in [(2025,22),(2026,4),(2026,15)]]
        self.assertEqual([s["title"] for s in sort_ward(w)["sources"]],
                         [f"第4回定例会(12月{day}日議決)" for day in [15,4,22]])

    def test_archive_is_stable(self):
        files = list(ROOT.glob("[0-9][0-9][0-9][0-9][0-9]/ward.json"))
        self.assertEqual(len(files),1788)
        seeds = json.loads((ROOT/"councils.json").read_text())
        self.assertEqual({p.parent.name for p in files}, set(seeds))
        self.assertEqual([sum(c.startswith(p) and not c.endswith("000") for c in seeds) for p in sorted(json.loads((ROOT/"regions.json").read_text()))], [179,40,33,35,25,35,59,44,25,35,63,54,62,33,30,15,19,17,27,77,42,35,54,29,19,26,43,41,39,30,19,19,27,23,19,24,17,20,34,60,20,21,45,18,26,43,41])
        self.assertEqual(sum(c.endswith("000") for c in seeds),47)
        for path in files:
            w = json.loads(path.read_text())
            self.assertEqual(w["code"],path.parent.name)
            self.assertIn(w["url"], seeds[w["code"]])
            self.assertEqual(sort_ward(copy.deepcopy(w)),w)

if __name__=="__main__":
    unittest.main()
