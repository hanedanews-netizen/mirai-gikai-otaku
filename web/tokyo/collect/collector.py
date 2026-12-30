"""One-council deterministic crawl and durable, metadata-only review cache."""
from __future__ import annotations

import heapq
import json
import math
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import documents
from .extract import TERMS, PORTAL, classify, clean, document, form_data, normalize
from .network import Client, Issue, atomic_json, digest, host_of, hostname, load_json, provider, safe_url

SCHEMA = 1
_WEIGHTS = {
    "付帯決議": 0, "議員提出議案": 6, "議決・採決結果": 7, "議会だより・別冊": 7,
    PORTAL: 5, "委員会・審査報告": 8, "会議録": 8, "録画目次": 10, "議会案内": 16,
}
_HOLD = "本文の未取得・検索範囲の不足を公表の有無と区別する。"


@dataclass(frozen=True)
class Config:
    cache_dir: Path
    limit: int = 30
    delay: float = 1.5
    timeout: float = 15
    max_seconds: float = 180
    max_depth: int = 4
    max_bytes: int = 24000000
    max_pages: int = 80
    ocr_pages: int = 8
    ocr: str = "auto"
    allowed_hosts: tuple[str, ...] | None = None
    refresh: bool = False
    offline: bool = False
    ttl_hours: float = 24
    search_forms: bool = True

    def __post_init__(self):
        object.__setattr__(self, "cache_dir", Path(self.cache_dir))
        if self.allowed_hosts is not None:
            if isinstance(self.allowed_hosts, str):
                raise ValueError("allowed_hosts はホスト名の配列で指定してください。")
            object.__setattr__(self, "allowed_hosts", tuple(hostname(h) for h in self.allowed_hosts))
        for v, low, high in ((self.limit, 1, 48), (self.max_depth, 0, 9),
                             (self.max_pages, 1, 400), (self.ocr_pages, 0, 100),
                             (self.max_bytes, 1024, 64000000)):
            if type(v) is not int or not low <= v <= high:
                raise ValueError("収集上限の設定が範囲外です。")
        for v, low, high in ((self.delay, 1, 60), (self.timeout, 1, 90),
                             (self.max_seconds, 1, 3600), (self.ttl_hours, 0, 8760)):
            if not math.isfinite(v) or not low <= v <= high:
                raise ValueError("時間設定が範囲外です。")
        if self.ocr not in ("auto", "off", "always") or (self.refresh and self.offline):
            raise ValueError("OCRまたは差分取得の設定が不正です。")


def validate(row):
    if (not isinstance(row, dict) or not isinstance(row.get("code"), str) or
            not re.fullmatch(r"[0-9]{5}", row["code"]) or
            not all(isinstance(row.get(k), str) and 0 < len(row[k].strip()) <= 90
                    for k in ("name", "pref")) or
            not isinstance(row.get("urls"), list) or len(row["urls"]) > 5000):
        raise ValueError("議会コード・名称・都道府県・URL配列を確認してください。")
    return {k: clean(row[k], 90) for k in ("code", "name", "pref")}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Job:
    url: str
    title: str = ""
    kind: str = "議会案内"
    depth: int = 0
    source_url: str = ""
    query: str = ""
    params: dict | None = None


def base_record(meta, job):
    return dict(**meta, url=job.url, source_url=job.source_url, kind=job.kind,
                title=job.title, query=job.query, status="ok", method="", sha256="",
                checked_at=now(), hits=[], review_required=False, reason="",
                fetch_state="not_fetched", http_status=None, chars=0)


def problem(meta, job, issue):
    row = base_record(meta, job)
    row.update(status=issue.status, reason=issue.reason, http_status=issue.http or None,
               review_required=True)
    return row


def _validators(headers):
    val = {}
    et = headers.get("etag", "")
    if re.fullmatch(r'(?:W/)?"[a-zA-Z0-9._:+-]{1,128}"', et):
        val["If-None-Match"] = et
    dt = headers.get("last-modified", "")
    if re.fullmatch(r"[a-zA-Z0-9, :+-]{5,60}", dt):
        val["If-Modified-Since"] = dt
    return val


def _priority(link, depth, repeated):
    score = _WEIGHTS.get(link["kind"], 15) + min(20, repeated * 3)
    if link.get("frame"):
        score -= 9
    label = normalize(link["title"])
    if re.search("最終日|閉会|委員長報告|別冊|議会会議録|議員提出|会議録検索", label):
        score -= 4
    if re.search("平成|昭和|201[0-9]年", label):
        score += 26
    return score + (depth - 1) * 2


def _read_cached(path, job, hosts):
    old = load_json(path)
    try:
        if not (old.get("schema") == SCHEMA and old.get("requested") == job.url and
                old.get("query") == job.query and isinstance(old.get("record"), dict) and
                old["record"].get("url") and isinstance(old.get("links"), list) and
                isinstance(old.get("updated"), (float, int)) and
                host_of(safe_url(old["record"]["url"])) in hosts and
                isinstance(old["record"].get("hits"), list) and "checked_at" in old["record"]):
            return {}
    except (Issue, ValueError, KeyError, TypeError):
        return {}
    return old


def _visit(client, cfg, profile, meta, job, hosts, end):
    # Cache keys include analysis settings. OCR installation and changed profiles
    # require a fresh parse instead of silently accepting a previously terse read.
    key = digest(json.dumps([profile, job.url, job.query, job.kind, job.params], sort_keys=True))
    path = cfg.cache_dir / "pages" / meta["code"] / (key + ".json")
    old = _read_cached(path, job, hosts)
    if old and (cfg.offline or (not cfg.refresh and
                               0 <= time.time() - old["updated"] < 3600 * cfg.ttl_hours)):
        record = dict(old["record"], **meta, source_url=job.source_url, fetch_state="cached")
        return record, old["links"], old.get("search")
    if cfg.offline:
        raise Issue("offline_miss", "オフライン実行。保存済みの抽出記録がない。")
    form = form_data(job.params, job.query) if job.query else None
    r = client.fetch(job.url, hosts, validators=old.get("validators"), form=form)
    if r.status == 304 and not old:
        raise Issue("http_error", "前回記録のない304応答。", 304)
    sha = old["record"]["sha256"] if r.status == 304 else digest_bytes(r.data)
    if old and sha == old["record"]["sha256"] and r.url == old["record"]["url"]:
        rec = dict(old["record"], **meta, source_url=job.source_url,
                   fetch_state="not_modified" if r.status == 304 else "same_content",
                   checked_at=now(), http_status=r.status)
        old.update(updated=time.time(), record=rec)
        if r.status != 304:
            old["validators"] = _validators(r.headers)
        atomic_json(path, old)
        return rec, old["links"], old.get("search")
    if r.status == 304:
        raise Issue("http_error", "転送先を照合できない304応答。", 304)
    content_type = r.headers.get("content-type", "").lower()
    if not r.data:
        raise Issue("empty", "応答本文が空。", 200)
    if r.data.startswith(b"%PDF-"):
        detail = documents.pdf_document(r.data, folder=cfg.cache_dir, kind=job.kind,
                                        mode=cfg.ocr, max_pages=cfg.max_pages,
                                        ocr_pages=cfg.ocr_pages, end=end)
    elif ("application/pdf" in content_type or
          ("html" not in content_type and not r.data.lstrip().startswith(b"<") and
           not content_type.startswith("text/plain"))):
        raise Issue("unsupported", "PDF・公開HTML以外の形式。原典を手動で確認。", 200)
    else:
        try:
            detail = document(r.data, r.url, content_type, job.kind)
        except Issue as e:
            if e.status in ("maintenance", "blocked"):
                client.halt(host_of(r.url), e)
            raise
    links = detail.pop("links")
    search = detail.pop("search", None)
    notes = detail.pop("notes")
    if search:
        if not cfg.search_forms:
            notes.append("公開検索フォームの送信は無効。")
        elif job.query:
            notes.append("検索結果へ遷移したか未確認。")
    if len(detail["hits"]) >= 24:
        notes.append("多数の候補があるため全文も確認。")
    needs_review = bool(detail["hits"] or notes)
    if detail["hits"]:
        notes.append("語の一致のみ。議会・対象議案・会期・採決主体・採否を原典で確認。")
    rec = base_record(meta, job)
    rec.update(detail)
    rec.update(
        title=detail.get("title") or job.title, url=r.url,
        status="partial" if detail.get("partial") or (not detail["chars"] and not links) else "ok",
        reason=" ".join(notes), http_status=r.status, review_required=needs_review,
        sha256=sha, fetch_state="changed" if old else "downloaded",
        checked_at=now())
    # Never cache HTML, raw files, credentials, headers other than HTTP validators,
    # JS, login forms, or machine-local filenames.
    atomic_json(path, dict(schema=SCHEMA, requested=job.url, query=job.query,
                           updated=time.time(), validators=_validators(r.headers),
                           record=rec, links=links, search=search))
    return rec, links, search


def digest_bytes(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


def collect_one(row: dict, config: Config, *, client: Client | None = None):
    """Yield review records for one validated council. No side effects outside cache_dir."""
    meta = validate(row)
    end = time.monotonic() + config.max_seconds
    client = client or Client(config.cache_dir, config.delay, config.timeout, config.max_bytes)
    client.start(deadline=end, limit=config.limit)
    fallback = Job("", kind="調査状況")
    if not row["urls"]:
        yield problem(meta, fallback, Issue("no_url", "公式URL未登録のため未確認。"))
        return
    hosts = set(config.allowed_hosts or ())
    seeds, invalid = [], set()
    for value in row["urls"]:
        try:
            url = safe_url(value)
            if config.allowed_hosts is None:
                hosts.add(host_of(url))
            if host_of(url) not in hosts:
                raise Issue("out_of_scope", "登録ホスト以外の入口は保留。")
            seeds.append(url)
        except Issue as exc:
            if exc.status not in invalid:
                invalid.add(exc.status)
                yield problem(meta, fallback, exc)
    if not seeds:
        return
    config.cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    profile = [SCHEMA, config.ocr, config.max_pages, config.ocr_pages,
               documents.languages() if config.ocr != "off" else ()]
    heap, added, done, flagged = [], set(), set(), set()
    def schedule(priority, task):
        identity = task.url, task.query
        if identity in added or len(added) >= 6000:
            return
        added.add(identity)
        heapq.heappush(heap, (priority, len(added), task))

    for i, url in enumerate(dict.fromkeys(seeds)):
        schedule(min(13, i), Job(url, kind=classify("", url, "議会案内")))
    reason = ""
    while heap:
        if time.monotonic() >= end:
            reason = "time_limit"
            break
        if len(done) >= config.limit:
            reason = "limit"
            break
        _, _, job = heapq.heappop(heap)
        done.add((job.url, job.query))
        try:
            rec, children, search = _visit(client, config, profile, meta, job, hosts, end)
        except Issue as exc:
            yield problem(meta, job, exc)
            if exc.status in ("limit", "time_limit"):
                return
            continue
        except (UnicodeError, ValueError, RecursionError, OverflowError):
            yield problem(meta, job, Issue("parse_error", "資料の構造を読み取れない。"))
            continue
        if job.depth >= config.max_depth:
            # Document frames are structural wrappers, not extra browsing levels.
            frames = [link for link in children if link.get("frame") and config.max_depth > 0]
            if len(children) > len(frames) or search:
                rec = dict(rec, review_required=True,
                           reason=(rec["reason"] + " 深さ上限のため下層の資料は未確認。").strip())
            children, search = frames, None
        yield rec
        if (search and not job.query and config.search_forms and
                re.search(r"/g0[78]v_search[.]asp$", urlsplit(rec["url"]).path, re.I)):
            for word in TERMS:
                schedule(-2, Job(rec["url"], rec["title"], PORTAL, job.depth + 1,
                                 rec["url"], word, search))
        spread = {}
        for link in children:
            try:
                url = safe_url(link["url"])
            except (Issue, ValueError, TypeError, KeyError):
                continue
            h = host_of(url)
            if link.get("frame") and urlsplit(url).path.lower().endswith("/voiweb.exe"):
                # Navigation panes are not primary meeting text and consume the
                # scarce per-council request allowance.
                if re.search(r"(?:[?&])ACT=(?:201|202|204)(?:&|$)", url, re.I):
                    continue
            if h not in hosts:
                if (provider(h) or link.get("kind") == PORTAL) and h not in flagged and len(flagged) < 8:
                    flagged.add(h)
                    yield problem(meta, Job(url, link.get("title", ""), PORTAL,
                                           job.depth + 1, rec["url"]),
                                  Issue("out_of_scope", "独立した検索先の登録ホスト確認が必要。未取得。"))
                continue
            family = link.get("kind") or "議会案内"
            rank = _priority(link, job.depth + 1, spread.get(family, 0))
            spread[family] = spread.get(family, 0) + 1
            depth = job.depth if link.get("frame") else job.depth + 1
            schedule(rank, Job(url, link.get("title", ""), family, depth, rec["url"]))
    if reason:
        note = "時間上限" if reason == "time_limit" else "件数上限"
        yield problem(meta, fallback, Issue(reason, note + "で未読のリンクあり。" + _HOLD))
