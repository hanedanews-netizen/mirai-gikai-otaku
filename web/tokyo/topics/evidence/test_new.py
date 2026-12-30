from . import validate as ev
import unittest

class ReviewAdditions(unittest.TestCase):
    def setUp(self):
        self.rows=ev.load()

    def test_budget_is_not_rider(self):
        row=next(x for x in self.rows if x["code"]=="03210" and x["number"]=="発議第1号" and x["date"]=="2026-03-17")
        self.assertEqual([row[k] for k in ["kind","body","result"]],["付帯決議","本会議","否決"])
        self.assertIn("議案第16号",row["target"])
        self.assertEqual(len(row["sources"]),2)
        with self.assertRaises(ValueError):
            ev.validate([dict(row,result="可決",summary="予算の議決。")])

    def test_four_distinct_araka_votes(self):
        a=[x for x in self.rows if x["code"]=="13118" and x["date"]=="2023-09"]
        for i,school in [(6,"上尾久保育園"),(7,"南千住さくら保育園")]:
            b={x["number"]:x for x in a if school in x["target"]}
            rider=b[f"議員提出議案第{i}号"]
            self.assertEqual(rider["kind"],"付帯決議")
            self.assertIn(f"議案第{i+20}号",rider["target"])
            self.assertEqual(b[f"議案第{i+20}号"]["kind"],"公共施設")

    def test_ome_two_bills_one_rider(self):
        a=[x for x in self.rows if x["code"]=="13205" and x["date"]=="2026-09-29"]
        self.assertTrue(all(x["body"]=="本会議" for x in a))
        rider=next(x for x in a if x["number"]=="議員提出議案第1号")
        for n in [50,51]:
            self.assertIn(f"第{n}号",rider["target"])
            self.assertTrue(any(x["kind"]=="公共施設" and x["number"]==f"議案第{n}号" for x in a))
