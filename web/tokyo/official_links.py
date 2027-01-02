"""Offline audit of *observed* meeting-search links. Run from web/tokyo.

The result is a staged copy for review, never an instruction to publish
candidate text or to trust unrelated hosts. Uses only locally collected files.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import json
import os
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
from collect.network import safe_url, host_of, provider, Issue
from collect.extract import PORTAL

LABEL = r"[a-z][a-z0-9-]{1,48}"
UNIT = r"(?:city|town|vill|pref|ward)"
TENANT = r"(?:pref_)?"+LABEL
BOOK = "会議録"
VIDEO = "録画目次"


def destination(url):
    """Only stable, read-only provider landing pages. No IDs from titles."""
    p = urlsplit(url)
    h = p.hostname
    if not provider(h) or p.query or p.fragment or '%' in p.path:
        return None
    if h == "ssp.kaigiroku.net":
        m = re.fullmatch(r"/tenant/("+TENANT+r")/(?:(?:Sp)?(?:Top|MinuteSearch|MinuteBrowse)\.html|(?:pg/)?index\.html)?", p.path)
        if m:
            return m[1], BOOK
    elif h == "smart.discussvision.net":
        m = re.fullmatch(r"/smart/tenant/("+TENANT+r")/WebView/rd/council(?:_1)?\.html", p.path)
        if m:
            return m[1], VIDEO
    elif h == "www.kensakusystem.jp":
        m = re.fullmatch(r"/("+LABEL+r")/(?:index\.html?)?", p.path)
        if m:
            tenant = re.sub(r"-vod[0-9]*$", "", m[1])
            return tenant, VIDEO if tenant != m[1] else BOOK
    elif h.endswith(".gijiroku.com"):
        m = re.fullmatch("("+LABEL+r")\.gijiroku\.com", h)
        if m and re.fullmatch(r"/(?:(?:voices|kaigiroku)/)?(?:index\.(?:asp|html?))?", p.path):
            tenant = re.sub(r"-?(?:city|shigikai|gikai)$", "", m[1])
            if tenant not in ("www", "www2", "smart", "vod"):
                return tenant, BOOK
    elif h.endswith(".dbsr.jp"):
        m = re.fullmatch(r"www\.("+UNIT+r")\.("+LABEL+r")(?:\.("+LABEL+r"))?\.dbsr\.jp", h)
        if m and re.fullmatch(r"/(?:index\.php/?)?", p.path):
            return m[2], BOOK
    return None


def owned(src, dest, name):
    """Require exact municipality slug in the registered official hostname."""
    if not re.fullmatch(TENANT, name):
        return False
    domain = re.sub(r"^(?:(?:www[0-9]?|gikai|shigikai|council|assembly)\.)+", "", src)
    canonical = re.fullmatch("("+UNIT+r")\.("+LABEL+r")(?:\.("+LABEL+r"))?\.jp", domain)
    if canonical:
        if canonical[1]=="pref" and not dest.endswith(".dbsr.jp"):
            # A prefecture and its capital frequently share the same romanisation.
            return name in {"pref"+canonical[2], "pref-"+canonical[2], "pref_"+canonical[2]}
        if canonical[2] != name:
            return False
        if dest.endswith(".dbsr.jp"):
            if dest.split(".")[1] != canonical[1]:
                return False
            if canonical[3] not in (None, "lg") and dest.split(".")[3] != canonical[3]:
                return False
        return True
    named = re.fullmatch("("+LABEL+r")-("+UNIT+r")\.("+LABEL+r")\.jp", domain)
    if named and dest.endswith(".dbsr.jp"):
        return (named[1] == name and dest == f"www.{named[2]}.{name}.{named[3]}.dbsr.jp")
    # Require the *whole* registered name, not arbitrary substrings,
    # prefecture names, decorative labels or article text.
    return bool(re.fullmatch(r"(?:e-|(?:gikai-)?(?:town|city|vill)-)?"+re.escape(name)+
                             r"(?:-shigikai|-gikai|city)?\.(?:lg\.jp|jp|org)", domain))


def load(path):
    return json.loads(path.read_bytes())


def records(origin):
    paths = [origin] if origin.is_file() else sorted(p for p in origin.iterdir()
                    if re.fullmatch(r"[0-9]{5}", p.name) and p.is_file())
    if not paths:
        raise ValueError("No completed councils")
    for p in paths:
        with p.open(encoding="utf8") as stream:
            for line in stream:
                item = json.loads(line)
                if origin.is_dir() and item["code"] != p.name:
                    raise ValueError("Council shard mismatch")
                yield item


def valid_html(row):
    return (row.get("status") == "ok" and row.get("method") == "HTML"
            and row.get("http_status") == 200 and row.get("chars", 0) > 0
            and not row.get("query") and re.fullmatch(r"[a-f0-9]{64}", row.get("sha256", "")))


def link_proof(cache, code, source, hashes, target):
    # Confirm exact anchor in the same original HTML extraction, independent
    # of the out_of_scope line. Do not return or log titles or excerpts.
    for path in sorted((cache / "pages" / code).glob("*.json")):
        entry = load(path)
        r = entry.get("record", {})
        if (r.get("code") == code and r.get("url") == source
                and r.get("sha256") in hashes and valid_html(r)
                and any(x.get("url") == target for x in entry.get("links", []))):
            return r["sha256"]
    return None


def audit(origin, cache, seeds, extra, registry):
    sources, holds, processed = defaultdict(set), [], set()
    for r in (origin if isinstance(origin,list) else records(origin)):
        c = r['code']
        if c not in seeds or r["name"] != registry[c]["name"] or r["pref"] != registry[c]["prefecture"]:
            raise ValueError("Council registration mismatch " + c)
        processed.add(c)
        if valid_html(r):
            sources[c, r["url"]].add(r["sha256"])
        if (r["status"] == "out_of_scope" and r["kind"] == PORTAL and
                r.get("review_required") and r.get("source_url") and
                r.get("reason") == "独立した検索先の登録ホスト確認が必要。未取得。"):
            holds.append((c, r["source_url"], r["url"]))
    counts, links = Counter(), defaultdict(list)
    reserved, origins = defaultdict(set), defaultdict(set)
    existing, proposed = defaultdict(set), defaultdict(set)
    for code, urls in seeds.items():
        for url in urls:
            origins[host_of(url)].add(code)
        for url in list(urls) + [x["url"] for x in extra.get(code, [])]:
            reserved[url].add(code)
            if provider(host_of(url)):
                d = destination(url)
                if d:
                    existing[host_of(url), d].add(code)
    for code, source, url in sorted(set(holds)):
        try:
            if safe_url(source) != source or safe_url(url) != url:
                raise ValueError
        except (Issue, ValueError):
            counts["invalid"] += 1
            continue
        dest = destination(url)
        if not dest:
            counts["unsupported"] += 1
            continue
        tenant, family = dest
        h = host_of(source)
        if (origins.get(h) != {code} or provider(h) or not owned(h, host_of(url), tenant)):
            counts["unmatched_tenant"] += 1
            continue
        if url in reserved or (host_of(url),dest) in existing:
            counts["already_registered"] += 1
            continue
        hashes = sources.get((code, source))
        sha = hashes and link_proof(cache, code, source, hashes, url)
        if not sha:
            counts["missing_anchor_proof"] += 1
            continue
        proposed[host_of(url), dest].add(code)
        links[url].append((code, source, sha, family))
    additions, proof = defaultdict(list), []
    for url, owners in sorted(links.items()):
        if len(proposed[host_of(url), destination(url)]) != 1:
            counts["ambiguous"] += 1
            continue
        code, source, sha, family = sorted(owners)[0]
        additions[code].append(dict(url=url, source=source, type=family))
        proof.append(dict(code=code, source=source, url=url, sha256=sha))
        counts[family] += 1
    return additions, proof, dict(processed=len(processed), observed=len(holds),
        newCouncils=len(additions), newLinks=len(proof), counts=dict(counts))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True, type=Path)
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--partial", action="store_true", help="allow a progress snapshot")
    a = p.parse_args()
    if a.output.resolve().is_relative_to(ROOT.parents[1]):
        raise SystemExit("Use a private work directory outside the Git checkout")
    os.umask(0o077)
    seeds, extra = load(ROOT/"councils.json"), load(ROOT/"topics/extra.json")
    regions = load(ROOT/"regions.json")
    reg = {code:dict(name=load(ROOT/code/"ward.json")["name"], prefecture=regions[code[:2]]) for code in seeds}
    if set(seeds) != set(reg) or len(seeds) != 1788 or not (a.cache/"pages").is_dir():
        raise SystemExit("Invalid roster or missing private cache")
    additions, proof, report = audit(a.input, a.cache, seeds, extra, reg)
    if report["processed"] != 1788 and not a.partial:
        raise SystemExit("Incomplete national scan")
    for code, items in additions.items():
        extra.setdefault(code, []).extend(items)
    report.update(totalCouncils=len(extra),totalLinks=sum(map(len,extra.values())))
    a.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, data in [("extra", dict(sorted(extra.items()))), ("added", dict(sorted(additions.items()))), ("proof", proof), ("stats", report)]:
        path = a.output/(name+".json")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2,
                       sort_keys=False)+"\n",encoding="utf8")
        tmp.replace(path)
    print(json.dumps(report,ensure_ascii=False))


if __name__ == "__main__":
    main()
