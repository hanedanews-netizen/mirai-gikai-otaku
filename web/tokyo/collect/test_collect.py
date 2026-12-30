"""Offline tests. All URLs are reserved example domains."""
import contextlib
import io
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from collect import Config, collect_one
from collect import documents, network
from collect.__main__ import main
from collect.extract import candidates, document
from collect.network import Client, Issue, Response, safe_url

HOST = "town.example"
ROOT = "https://" + HOST
INDEX = ROOT + "/council/"
ROBOTS = ROOT + "/robots.txt"
ROW = dict(code="00001", name="例示町", pref="例示県", urls=[INDEX])
HTML = {"content-type": "text/html; charset=UTF-8"}


def page(text, headers=None):
    return Response(200, text.encode(), {**HTML, **(headers or {})})


class Fake:
    def __init__(self, replies):
        self.calls = []
        self.replies = {ROBOTS: Response(404), **replies}

    def __call__(self, url, headers, limit, timeout, form):
        self.calls.append((url, headers, form))
        rv = self.replies[url]
        if isinstance(rv, list):
            rv = rv.pop(0)
        if isinstance(rv, Issue):
            raise rv
        return rv


class TestSecurity(unittest.TestCase):
    def test_public_https_only(self):
        for bad in ("", "http://town.example/", "file:///x", "javascript:x",
                    "ftp://town.example/file", "https://town.example:444/",
                    "https://town.example@foreign.example/x", "https://town.example\\@bad.example",
                    "https://127.0.0.1/", "https://[::1]/", "https://host.internal/",
                    ROOT + "/?Token=sensitive", ROOT + "/?%74oken=secret",
                    ROOT + "/?code=abc", ROOT + "/?X-Amz-Signature=secret",
                    ROOT + "/logout", ROOT + "/?url=https%3a%2f%2fforeign.example",
                    ROOT + "/%0aX-Header", ROOT + "/?secret=hidden"):
            with self.subTest(value=bad), self.assertRaises(Issue):
                safe_url(bad)
        self.assertEqual(safe_url("../document?id=22#page=3", INDEX), ROOT + "/document?id=22")
        self.assertNotIn("議", safe_url(ROOT + "/議会"))

    def test_dns_rejects_if_any_answer_is_not_public(self):
        def addresses(ip):
            return [(socket.AF_INET, None, None, None, ("8.8.8.8", 0)),
                    (socket.AF_INET6 if ":" in ip else socket.AF_INET, None, None, None, (ip, 0))]
        for addr in ("0.0.0.0", "127.0.0.1", "192.168.1.1", "169.254.169.254", "10.0.0.1",
                     "100.64.0.1", "224.0.0.1", "::1", "::ffff:10.0.0.1", "2001:db8::1",
                     "fe80::1", "fc00::1", "ff02::1", "64:ff9b::7f00:1"):
            with self.subTest(ip=addr), patch.object(socket, "getaddrinfo", return_value=addresses(addr)):
                with self.assertRaises(Issue):
                    network.public_address(HOST)
        with patch.object(socket, "getaddrinfo", return_value=addresses("8.8.8.8")):
            self.assertEqual(network.public_address(HOST), "8.8.8.8")

    def test_tls_uses_original_host_and_pinned_ip(self):
        with patch.object(network, "public_address", return_value="8.8.8.8"), \
                patch("http.client.HTTPSConnection") as connection, \
                patch.object(socket, "create_connection") as connect:
            instance = connection.return_value
            instance.getresponse.return_value.status = 404
            network.request(INDEX, {}, 4096, 2)
            self.assertEqual(connection.call_args.args[0], HOST)
            instance._create_connection((HOST, 443), 3)
            self.assertEqual(connect.call_args.args[0], ("8.8.8.8", 443))

    def test_shift_jis_display_title_preserves_kanji(self):
        encoded = ROOT + "/voices/cgi/voiweb.exe?ACT=203&TITL_SUBT=%97%5C%8EZ"
        self.assertEqual(safe_url(encoded), encoded)
        for value in (ROOT + "/%5Cfile", ROOT + "/?name=%5Cfile",
                      ROOT + "/voices/cgi/voiweb.exe?TITL_SUBT=%5Cfile"):
            with self.assertRaises(Issue):
                safe_url(value)

    def test_limits(self):
        for bad in ({"limit": 49}, {"delay": .01}, {"max_depth": -1},
                    {"offline": True, "refresh": True}, {"max_seconds": float("nan")}):
            with self.assertRaises(ValueError):
                Config(cache_dir=Path("."), **bad)


class TestExtraction(unittest.TestCase):
    def test_vertical_split_reverse_and_context(self):
        hits = candidates("委員会で附\n帯 決\n議 案は否決。 国会の付帶意見。議決帯附。", page=5)
        self.assertEqual([h["term"] for h in hits], ["附帯決議案", "付帯意見", "議決帯附"])
        self.assertIn("分割・逆順表記", hits[0]["flags"])
        self.assertIn("他機関の可能性", hits[0]["flags"])
        self.assertIn("否決語あり", hits[0]["flags"])
        self.assertIn("意見・条件を決議と区別", hits[1]["flags"])
        self.assertFalse(candidates("附帯工事と附帯設備、世帯数、決議案の提出。"))
        self.assertTrue(candidates("決議を付した。"))

    def test_categories_and_markup(self):
        labels = ("議会だより", "別冊", "議員提出議案", "議決結果", "予算決算委員会", "議会会議録", "録画目次")
        body = "<main>" + "".join(f'<a href="/doc{i}">{x}</a>' for i, x in enumerate(labels))
        d = document((body + "<script>附帯決議</script></main>").encode(), INDEX, "", "")
        self.assertFalse(d["hits"])
        self.assertEqual({x["kind"] for x in d["links"]},
                         {"議会だより・別冊", "議員提出議案", "議決・採決結果",
                          "委員会・審査報告", "会議録", "録画目次"})

    def test_legacy_document_encoding(self):
        d = document('<html><meta charset="Shift_JIS"><p>附帯決議</p></html>'.encode("cp932"),
                     INDEX, "", "会議録")
        self.assertEqual(d["hits"][0]["term"], "附帯決議")


class TestIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cache = self.root / "cache"
        no_wait = patch.object(Client, "_lease", return_value=contextlib.nullcontext())
        no_wait.start()
        self.addCleanup(no_wait.stop)

    def run_fake(self, fake, row=None, **kwargs):
        kwargs.setdefault("ocr", "off")
        cfg = Config(cache_dir=self.cache, **kwargs)
        return list(collect_one(ROW if row is None else row, cfg, client=Client(self.cache, transport=fake)))

    def test_empty_and_unapproved_seed(self):
        fake = Fake({})
        empty = self.run_fake(fake, {**ROW, "urls": []})
        self.assertEqual(empty[0]["status"], "no_url")
        denied = self.run_fake(fake, allowed_hosts=("other.example",))
        self.assertEqual(denied[0]["status"], "out_of_scope")
        http = self.run_fake(fake, {**ROW, "urls": ["http://town.example/"]})
        self.assertEqual(http[0]["status"], "http_deferred")
        self.assertFalse(fake.calls)

    def test_no_secrets_or_executable_content(self):
        fake = Fake({INDEX: page('<input type="hidden" value="MUST_NOT_PERSIST">'
                                 '<script>悪意ある付帯決議</script>'
                                 '<a href="/?token=MUST_NOT_PERSIST">議会だより</a>'
                                 '<a href="https://foreign.example/calendar">議事日程</a>'
                                 '<a href="https://outside.gijiroku.com/">会議録検索</a>'
                                 '<a href="/news">議会広報 別冊</a>'),
                     ROOT + "/news": page("<p>附帯決議案を提出したい。</p>")})
        data = self.run_fake(fake)
        self.assertEqual([c[0] for c in fake.calls], [ROBOTS, INDEX, ROOT + "/news"])
        self.assertNotIn("MUST_NOT_PERSIST", json.dumps(data))
        self.assertNotIn("MUST_NOT_PERSIST", "".join(p.read_text() for p in self.cache.rglob("*.json")))
        self.assertFalse(data[0]["hits"])
        self.assertIn("out_of_scope", {r["status"] for r in data})
        self.assertTrue(data[-1]["review_required"])
        self.assertNotIn("confirmed", data[-1])

    def test_redirect_robots_and_budget(self):
        for target in ("https://elsewhere.example/", "https://town.example.attacker.example/", "http://town.example/"):
            fake = Fake({INDEX: Response(302, headers={"location": target})})
            result = self.run_fake(fake)
            self.assertIn(result[0]["status"], ("out_of_scope", "http_deferred"))
            self.assertEqual(len(fake.calls), 2)
        fake = Fake({ROBOTS: page("User-agent: *\nDisallow: /private/"),
                     INDEX: Response(302, headers={"location": "/private/report"})})
        self.assertEqual(self.run_fake(fake)[0]["status"], "robots_denied")
        self.assertEqual(len(fake.calls), 2)
        fake = Fake({INDEX: Response(302, headers={"location": "/redirect/"})})
        self.assertEqual(self.run_fake(fake, limit=2)[0]["status"], "limit")
        self.assertEqual(len(fake.calls), 2)

    def test_unavailable_or_maintenance_and_rate_limits(self):
        for i, (response, state) in enumerate([
            (Response(503), "unavailable"), (Response(503, "定期メンテナンス中".encode()), "maintenance"),
            (page("<title>システムメンテナンス中</title>"), "maintenance"),
            (Response(429, headers={"retry-after": "1800"}), "rate_limited"),
            (Response(403), "blocked"), (Response(401), "blocked")]):
            self.cache = self.root / str(i)
            fake = Fake({INDEX: response})
            data = self.run_fake(fake, {**ROW, "urls": [INDEX, ROOT + "/b"]})
            self.assertTrue(all(x["status"] == state for x in data))
            retry = Fake({})
            self.assertEqual(self.run_fake(retry)[0]["status"], state)
            self.assertFalse(retry.calls)
            self.assertEqual(len(fake.calls), 2)

    def test_revalidation_and_resume_after_failure(self):
        other = ROOT + "/minutes"
        fake = Fake({
            INDEX: page('<a href="/minutes">本会議録</a>', {"etag": '"new-source"'}),
            other: Issue("timeout", "時間上限")})
        result = self.run_fake(fake)
        self.assertEqual(result[-1]["status"], "timeout")
        fake = Fake({other: page("<p>本会議の附帯決議案を採決</p>")})
        resumed = self.run_fake(fake)
        self.assertEqual(resumed[0]["fetch_state"], "cached")
        self.assertTrue(resumed[-1]["hits"])
        self.assertEqual([r[0] for r in fake.calls], [ROBOTS, other])
        changed = Fake({INDEX: Response(304), other: page("<p>資料改訂</p>")})
        rows = self.run_fake(changed, refresh=True)
        self.assertEqual(changed.calls[1][1]["If-None-Match"], '"new-source"')
        self.assertEqual(rows[0]["fetch_state"], "not_modified")
        self.assertEqual(rows[1]["fetch_state"], "changed")
        self.assertFalse(rows[1]["hits"])
        fake = Fake({})
        self.assertEqual(len(self.run_fake(fake, offline=True)), 2)
        self.assertFalse(fake.calls)

    def test_frames_and_meta(self):
        fake = Fake({INDEX: page('<meta http-equiv="refresh" content="0; url=/wrapper">'),
                     ROOT + "/wrapper": page('<frameset><frame src="meeting"></frameset>'),
                     ROOT + "/meeting": page("<p>議案第9号に対する附帯決議案</p>")})
        records = self.run_fake(fake)
        self.assertEqual(records[-1]["hits"][0]["term"], "附帯決議案")
        self.assertEqual(records[-1]["source_url"], ROOT + "/wrapper")

    def test_known_search_only(self):
        start = ROOT + "/voices/g08v_search.asp"
        form = ('<form action="g08v_search.asp" method="POST"><input name="FBKEY1">'
                '<input type="hidden" name="token" value="NEVERCOPY"></form>')
        frame = page('<iframe src="cgi/voiweb.exe?ACT=100"></iframe>')
        fake = Fake({start: [page(form), frame, frame],
                     ROOT + "/voices/cgi/voiweb.exe?ACT=100": page("<p>会議日程一覧 該当する発言は存在しません</p>")})
        result = self.run_fake(fake, {**ROW, "urls": [start]})
        self.assertEqual([r["query"] for r in result if r["query"]], ["附帯決議", "付帯決議"])
        sent = [r[2] for r in fake.calls if r[2]]
        self.assertEqual(len(sent), 2)
        self.assertTrue(all(b"FBKEY1=" in x and b"NEVERCOPY" not in x for x in sent))
        self.assertNotIn("NEVERCOPY", "".join(p.read_text() for p in self.cache.rglob("*.json")))

    def test_voices_body_frame_without_metadata_panes(self):
        outer = ROOT + "/voices/meeting.asp"
        transcript = ROOT + "/voices/voiweb.exe?ACT=203&TITL_SUBT=%97%5C%8EZ"
        fake = Fake({
            INDEX: page('<a href="/voices/meeting.asp">会議録</a>'),
            outer: page('<frameset><frame src="voiweb.exe?ACT=201">'
                        '<frame src="voiweb.exe?ACT=203&amp;TITL_SUBT=%97%5C%8EZ"></frameset>'),
            transcript: page("<p>予算委員会で附帯決議に賛成した。</p>")})
        result = self.run_fake(fake, max_depth=1)
        self.assertEqual(result[-1]["url"], transcript)
        self.assertTrue(result[-1]["hits"])

    def test_robots_refusal_stops_document_request(self):
        fake = Fake({ROBOTS: Response(503)})
        data = self.run_fake(fake)
        self.assertEqual(data[0]["status"], "unavailable")
        self.assertEqual([r[0] for r in fake.calls], [ROBOTS])

    def test_budget_and_timeout_are_not_explicit_denials(self):
        fake = Fake({INDEX: Issue("timeout", "通信中断")})
        result = self.run_fake(fake)
        self.assertEqual(result[0]["status"], "timeout")
        self.assertTrue(result[0]["review_required"])
        fake = Fake({})
        self.assertEqual(self.run_fake(fake, limit=1)[0]["status"], "limit")

    def test_does_not_submit_arbitrary_form(self):
        fake = Fake({INDEX: page('<form method="POST" action="submit"><input name="FBKEY1"></form>')})
        self.run_fake(fake)
        self.assertEqual(len(fake.calls), 2)
        self.assertFalse(any(c[2] for c in fake.calls))

    def test_partial_pdf_and_ocr(self):
        fake = Fake({INDEX: Response(200, b"%PDF-1.4\n%%EOF")})
        with patch.object(documents, "_run", return_value=b"Pages: 3\n"), \
                patch.object(documents, "_texts", return_value=["", ""]), \
                patch.object(documents, "languages", return_value=("jpn", "jpn_vert")), \
                patch.object(documents, "_ocr", return_value="本会議において令和六年度一般会計決算に対する付\n帯決議を審議しました。"):
            row = self.run_fake(fake, max_pages=2, ocr="auto", ocr_pages=1)[0]
        self.assertEqual(row["ocr_pages"], [1])
        self.assertEqual(row["unread_pages"], [2])
        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["hits"][0]["page"], 1)
        self.assertTrue(row["review_required"])
        self.assertFalse(list(self.cache.rglob("*.pdf")))

    def test_no_japanese_ocr_marks_image_unread(self):
        fake = Fake({INDEX: Response(200, b"%PDF-1.7\n%%EOF")})
        with patch.object(documents, "_run", return_value=b"Pages: 1\n"), \
                patch.object(documents, "_texts", return_value=[" "]), \
                patch.object(documents, "languages", return_value=()):
            row = self.run_fake(fake, ocr="auto")[0]
        self.assertTrue(row["review_required"])
        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["unread_pages"], [1])

    def test_cli_offline_and_atomic_failure(self):
        src, dest = self.root / "in.jsonl", self.root / "out.jsonl"
        start = ["--input", str(src), "--output", str(dest), "--cache", str(self.cache),
                 "--offline", "--ocr", "off"]
        with contextlib.redirect_stderr(io.StringIO()):
            src.write_text(json.dumps(ROW) + "\n")
            self.assertEqual(main(start), 0)
            saved = dest.read_bytes()
            self.assertEqual(json.loads(saved)["status"], "offline_miss")
            src.write_text(json.dumps(ROW) + "\n" + json.dumps(ROW) + "\n")
            self.assertEqual(main(start), 2)
            self.assertEqual(dest.read_bytes(), saved)


if __name__ == "__main__":
    unittest.main()
