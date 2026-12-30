import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main

from official_links import audit, destination, owned, PORTAL


class TestLinks(TestCase):
    def setUp(self):
        self.work = TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        self.dest = "https://ssp.kaigiroku.net/tenant/example/SpTop.html"
        self.source = "https://www.city.example.lg.jp/gikai/index.html"
        self.code = "01234"
        self.registry = {self.code: dict(name="架空市", prefecture="北海道")}
        self.seeds = {self.code: [self.source]}
        self.page = dict(name="架空市", pref="北海道", code=self.code, url=self.source,
            status="ok", method="HTML", http_status=200, chars=43, sha256="f"*64)
        self.hold = dict(name="架空市", pref="北海道", code=self.code, url=self.dest,
            status="out_of_scope", review_required=True, kind=PORTAL, source_url=self.source,
            reason="独立した検索先の登録ホスト確認が必要。未取得。", title="非掲載")
        self.cache = self.root/"pages"/self.code/"page.json"
        self.cache.parent.mkdir(parents=True)
        self.records = self.root/"input.jsonl"
        self.save()

    def save(self):
        self.records.write_text("\n".join(json.dumps(r) for r in [self.page,self.hold,self.hold]))
        self.cache.write_text(json.dumps(dict(record=self.page,links=[{"url":self.hold["url"]}])))

    def items(self, extra=None):
        return audit(self.records,self.root,self.seeds,extra or {},self.registry)

    def test_dedup(self):
        additions,proof,report = self.items()
        self.assertEqual(report["newLinks"],1)
        self.assertEqual(len(proof),1)
        self.assertEqual(additions[self.code],[{"source":self.source,"url":self.dest,"type":"会議録"}])
        self.assertFalse(self.items(extra=additions)[0])
        self.seeds[self.code].append(self.dest)
        self.assertFalse(self.items()[0])

    def test_wrong_source(self):
        self.seeds[self.code]=["https://www.city.another.lg.jp/gikai/"]
        self.assertFalse(self.items()[0])

    def test_wrong_tenant(self):
        self.hold["url"] = self.dest.replace("example","example2")
        self.save()
        self.assertFalse(self.items()[0])

    def test_server_allowlist(self):
        for dest in [self.dest+"?q=value",self.dest.replace("ssp.","others."),
                     self.dest.replace(".net/",".net.evil.org/"), self.dest+"#x",
                     self.dest.replace("SpTop","login"),self.dest.replace("https:", "http:")]:
            self.hold["url"] = dest
            self.save()
            self.assertFalse(self.items()[0])

    def test_missing_anchor_and_changed_hash(self):
        self.cache.write_text(json.dumps(dict(record=self.page,links=[])))
        self.assertFalse(self.items()[0])
        self.cache.write_text(json.dumps(dict(record={**self.page,"sha256":"a"*64},
             links=[{"url":self.dest}])))
        self.assertFalse(self.items()[0])

    def test_no_partial_or_failed(self):
        for status in ["blocked","partial","maintenance","timeout"]:
            self.page["status"]=status
            self.save()
            self.assertFalse(self.items()[0])

    def test_provider_and_region(self):
        self.assertTrue(owned("www.city.kami.akita.jp","www.city.kami.akita.dbsr.jp","kami"))
        self.assertFalse(owned("www.city.kami.akita.jp","www.city.kami.iwate.dbsr.jp","kami"))
        self.assertFalse(owned("www.pref.akita.jp","ssp.kaigiroku.net","akita"))
        self.assertTrue(owned("www.pref.akita.jp","ssp.kaigiroku.net","prefakita"))
        self.assertEqual(destination("https://smart.discussvision.net/smart/tenant/abc/WebView/rd/council.html"),
                         ("abc","録画目次"))



class TestDailyBudget(TestCase):
    def test_follows_only_within_http_budget(self):
        from unittest.mock import patch
        import topic_scan
        from collect import Config
        results=[]
        def collect(row, cfg, client):
            results.append((cfg.limit,row["urls"]))
            client.sent = 5
            return [{"status":"out_of_scope"}]
        row = dict(code="01234", name="架空市", pref="北海道", urls=["https://example.org/"])
        url="https://ssp.kaigiroku.net/tenant/example/SpTop.html"
        with TemporaryDirectory() as tmp, patch.object(topic_scan,"collect_one",collect), patch(
             "official_links.audit",return_value=({"01234":[{"url":url}]},[],{})):
            list(topic_scan.daily_documents(row,Config(cache_dir=tmp,limit=9)))
            self.assertEqual(results,[(9,row["urls"]),(4,[url])])
            results.clear()
            list(topic_scan.daily_documents(row,Config(cache_dir=tmp,limit=7)))
            self.assertEqual(results,[(7,row["urls"])])


if __name__=="__main__":
    main()
