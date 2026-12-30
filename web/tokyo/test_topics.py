import unittest
from collect.network import Issue, safe_url
from collect.extract import candidates
from topic_scan import allowance, page_leads, title_leads, lead_id, CYCLE


class Topics(unittest.TestCase):
    def test_split(self):
        hits = candidates("第4号 附\\n帶 決 議 案を否決".replace("\\n","\n"), 3, "OCR")
        self.assertEqual(hits[0]["topic"],"付帯決議")
        self.assertNotIn("result",hits[0])
        self.assertIn("画像原本との照合が必要", hits[0]["flags"])

    def test_pairing(self):
        raw = dict(checked="2026-12-29",pages=[dict(url="https://town.example/",rows=[
            ["図書館","職員の人事"],["税に関する条例"],["保育園","改修契約"]])])
        leads = list(page_leads(raw))
        self.assertEqual([i["term"] for i in leads],["保育園"])
        self.assertNotIn("result",leads[0])

    def test_supplement(self):
        doc = dict(url="https://town.example/",pdf=True,digest="a"*64,method="ocr-review",
                   text="附帯\f決議案\f本会議で附 帯 決 議 案を否決")
        raw = dict(checked="2026-12-29",supplements=[doc])
        hits = list(page_leads(raw))
        self.assertEqual([h["page"] for h in hits],[3])
        self.assertIn("画像原本との照合が必要",hits[0]["flags"])
        self.assertEqual(hits[0]["sha256"],doc["digest"])

    def test_identity(self):
        item = dict(name="体育館の整備に関する附 帯 決議",number="第2号",source="https://town.example/")
        ward = dict(sources=[dict(url=item["source"],year=2026,title="6月定例会")],bills=[dict(item,result="原案可決")],titleIndex=[item])
        leads = list(title_leads(ward))
        self.assertEqual(len({lead_id("13111",i) for i in leads}),2)
        self.assertNotIn("result",leads[0])
        self.assertNotEqual(lead_id("13111",leads[0]),lead_id("13107",leads[0]))

    def test_rotation(self):
        groups = [[i for i in range(1788) if i%CYCLE==j] for j in range(CYCLE)]
        self.assertEqual(sorted(sum(groups,[])),list(range(1788)))
        self.assertLessEqual(max(map(len,groups)),30)
        for raw in [{},{"attempts":48},{"attempts":2,"errors":[1]}, {"attempts":1,"remaining":1}]:
            self.assertEqual(allowance(raw),0)
        self.assertEqual(allowance({"attempts":44}),4)

    def test_official(self):
        for path in ("admin/gikai/","system/site/upload/live/gikai.pdf"):
            self.assertTrue(safe_url("https://town.example/"+path))
        for path in ("admin/","wp-admin/file","admin/login","upload?x=1"):
            with self.assertRaises(Issue):
                safe_url("https://town.example/"+path)

class DailyTopics(unittest.TestCase):
    def test_restore_missing_hash_and_retry(self):
        import json,tempfile
        from pathlib import Path
        from unittest.mock import patch
        import topic_scan
        row=dict(code="00001",urls=["https://example.org/"])
        with tempfile.TemporaryDirectory() as work, patch.object(topic_scan,"roster",return_value=[(row,{"sources":[]})]):
            root=Path(work)
            state=root/"state.json"
            state.write_text('{"retry":{"00001":1}}')
            raw=dict(code=row["code"],pages=[dict(url=row["urls"][0],digest="abc")],checked="2026-01-01",attempts=3)
            path=root/"00001.json"
            path.write_text(json.dumps(raw))
            failure=dict(url=row["urls"][0],status="timeout",hits=[])
            with patch.object(topic_scan,"collect_one",return_value=[failure]):
                counts=topic_scan.run(root/"review",root,True,state)
            self.assertEqual(counts["extra_docs_timeout"],1)
            self.assertNotIn("example.org",state.read_text())
            self.assertIn("00001",json.loads(state.read_text())["retry"])
            raw["errors"]=[1]
            raw["pages"][0]["digest"]="def"
            path.write_text(json.dumps(raw))
            stats=topic_scan.run(root/"review",root,True,state)
            self.assertEqual(stats["changed_sources"],1)
            self.assertEqual(stats.get("extra",0),0)

    def test_explicit_gateway_preserves_tls_host_and_fails_closed(self):
        from unittest.mock import patch
        import os
        from collect import network
        with patch.dict(os.environ,{"MIRAI_TRUST_ENV_GATEWAY":"1","HTTPS_PROXY":"http://proxy.example:3128"}), \
             patch.object(network,"public_address",return_value="1.1.1.1"), \
             patch.object(network.http.client,"HTTPSConnection") as gateway:
            gateway.return_value.request.side_effect=TimeoutError
            with self.assertRaises(network.Issue):
                network.request("https://example.org/",{},10,1)
            gateway.return_value.set_tunnel.assert_called_once_with("example.org",443)
            self.assertTrue(gateway.call_args.kwargs["context"].check_hostname)
            os.environ["HTTPS_PROXY"]="http://credentials@proxy.example"
            with self.assertRaises(network.Issue):
                network.request("https://example.org/",{},10,1)
            self.assertEqual(gateway.call_count,1)
