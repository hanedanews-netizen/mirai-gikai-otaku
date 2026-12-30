"""Bounded HTTP for official and explicitly permitted public sites, without cookies."""
from __future__ import annotations

import hashlib
from contextlib import contextmanager
try:
    import fcntl
except ImportError:
    fcntl = None
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import tempfile
import time
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

BOT = "MiraiCouncilReview"
AGENT = BOT + "/1.0 (+https://hanedanews.com/)"
_MAX_REDIRECTS = 4
PROVIDERS = (
    "gijiroku.com", "kensakusystem.jp", "kaigiroku.net", "dbsr.jp",
    "gsl-service.net", "discussvision.net",
)
_PRIVATE_KEY = re.compile(
    r"token|secret|passw|passwd|session|phpsessid|jsession|signature|signed|"
    r"authorization|api.?key|access.?key|credential|csrf|bearer|^auth|^code$|"
    r"^sid$|^key$|^sig$|^x.amz|^x.goog|^policy$|^srchid$|^ticket$|^cookie", re.I)
_UNSAFE_ACTION = re.compile(
    r"(?:^|[/=?&;])(?:logout|signin|signout|login|register|delete|unsubscribe|"
    r"password|edit|admin(?!/[^?])|wp-admin|wp-login|checkout|reserve|apply|submit|"
    r"feedback|create|remove|upload(?!/[^?])|update)(?:[/?&;.=_-]|$)", re.I)
_CONTROL = re.compile(r"[\x00-\x1f\x7f\\\\]")


class Issue(Exception):
    """Only curated status and reason strings are exported to review data."""
    def __init__(self, status: str, reason: str, http: int = 0):
        self.status, self.reason, self.http = status, reason, http
        super().__init__(reason)


def hostname(s: str) -> str:
    try:
        h = s.encode("idna").decode("ascii").lower().rstrip(".")
    except (UnicodeError, ValueError):
        h = ""
    if (len(h) > 253 or "." not in h or
            not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                    for part in h.split(".")) or
            h.endswith((".local", ".internal", ".localhost", ".onion", ".home", ".arpa")) or
            not re.fullmatch(r"[a-z][a-z0-9-]+", h.rsplit(".", 1)[-1])):
        raise Issue("invalid_url", "公開ドメイン名を確認できない。")
    return h


def safe_url(s: str, base: str = "") -> str:
    """Reject sensitive or invalid URLs before logging, caching or connecting."""
    if not isinstance(s, str) or len(s) > 3072 or not s.strip() or _CONTROL.search(s):
        raise Issue("invalid_url", "URLを確認できない。")
    try:
        parts = urlsplit(urljoin(base, s.strip()))
        scheme = parts.scheme.lower()
        if scheme == "http":
            raise Issue("http_deferred", "HTTPのため保留。登録済みHTTPSの確認が必要。")
        if (scheme != "https" or not parts.hostname or
                parts.username is not None or parts.password is not None or
                parts.port not in (None, 443 if scheme == "https" else 80)):
            raise ValueError
        host = hostname(parts.hostname)
        query_check = parts.query
        if parts.path.lower().endswith("/voiweb.exe"):
            # VOICES uses Shift_JIS: the trailing byte of 予 is 0x5c. Treat
            # it as part of a character only in a valid encoded display title.
            def title(m):
                try:
                    value = unquote(m[1], encoding="cp932", errors="strict")
                except UnicodeError:
                    return m[0]
                return "TITL_SUBT=" + quote(value, safe="")
            query_check = re.sub(r"(?i)(?<![^&])TITL_SUBT=([^&]*)", title, query_check)
        decoded = unquote(unquote(parts.path + "?" + query_check))
        params = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=100)
        if (_CONTROL.search(decoded) or _UNSAFE_ACTION.search(decoded) or
                any(_PRIVATE_KEY.search(unquote(k)) for k, _ in params) or
                re.search(r"(?i)(?:^|[;?&/])(?:phpsessid|jsessionid|sessionid|"
                          r"access_token|token|apikey|secret|password|sig|code)[:=/]", decoded)
                or re.search(r"https?://|[\w.%+-]+@[\w.-]+\.[A-Za-z]{2,}", decoded, re.I)):
            raise ValueError
        path = quote(parts.path or "/", safe="/%:@+;=-_.,!$'()*~")
        query = quote(parts.query, safe="=&;%:+,-._~!()*'/?[]")
    except (ValueError, UnicodeError):
        raise Issue("invalid_url", "安全に扱える公開URLの条件を満たさない。") from None
    return urlunsplit((scheme, host, path, query, ""))


def provider(h: str) -> bool:
    return any(h == p or h.endswith("." + p) for p in PROVIDERS)


def host_of(url: str) -> str:
    return urlsplit(url).hostname or ""


def public_address(host: str) -> str:
    try:
        rows = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        raise Issue("network_error", "ホスト名を解決できない。") from None
    ips = []
    for family, _, _, _, addr in rows:
        if family not in (socket.AF_INET, socket.AF_INET6):
            continue
        ip = ipaddress.ip_address(addr[0].split("%", 1)[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or
                ip.is_loopback or ip.is_link_local or ip.is_unspecified or
                (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or
                                      ip in ipaddress.ip_network("64:ff9b::/96")))):
            raise Issue("blocked", "公開インターネット上の接続先と確認できない。")
        ips.append(ip)
    if not ips:
        raise Issue("network_error", "接続先アドレスを解決できない。")
    return str(min(ips, key=lambda ip: ip.version))


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".writing-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def load_json(path: Path) -> dict:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass
class Response:
    status: int
    data: bytes = b""
    headers: dict = field(default_factory=dict)
    url: str = ""


def request(url: str, headers: dict, limit: int, timeout: float,
            form: bytes | None = None) -> Response:
    """Pin the validated address, while preserving SNI, certificate and Host checks."""
    parts = urlsplit(url)
    host = host_of(url)
    ip = public_address(host)
    if os.getenv("MIRAI_TRUST_ENV_GATEWAY") == "1":
        # Explicit opt-in for a managed egress gateway that enforces public
        # destinations. CONNECT resolves at the gateway. Keep origin TLS and
        # certificate verification; never retry a denial on a direct socket.
        proxy = urlsplit(os.environ.get("HTTPS_PROXY", ""))
        if (proxy.scheme != "http" or not proxy.hostname or proxy.username is not None
                or proxy.password or proxy.path not in ("", "/") or proxy.query or proxy.fragment):
            raise Issue("blocked", "管理ゲートウェイの設定を確認できない。")
        conn = http.client.HTTPSConnection(proxy.hostname, port=proxy.port or 80,
                 timeout=timeout, context=ssl.create_default_context())
        conn.set_tunnel(host, 443)
    else:
        conn = (http.client.HTTPSConnection(host, timeout=timeout, context=ssl.create_default_context())
                if parts.scheme == "https" else http.client.HTTPConnection(host, timeout=timeout))
        conn._create_connection = lambda addr, timeout, source_address=None: socket.create_connection(
            (ip, addr[1]), timeout=timeout, source_address=source_address)
    try:
        target = parts.path + ("?" + parts.query if parts.query else "")
        total_end = time.monotonic() + 3 * timeout
        conn.request("GET" if form is None else "POST", target, body=form, headers=headers)
        resp = conn.getresponse()
        hh = {k.lower(): v for k, v in resp.getheaders()}
        if resp.status != 200:
            brief = resp.read1(8192) if resp.status == 503 else b""
            return Response(resp.status, data=brief, headers=hh)
        if hh.get("content-encoding", "identity").lower() not in ("identity", ""):
            raise Issue("unsupported", "圧縮されたHTTP応答を処理できない。")
        length = hh.get("content-length")
        if length and length.isdigit() and int(length) > limit:
            raise Issue("too_large", "資料の容量が上限を超える。")
        data = bytearray()
        while True:
            if time.monotonic() > total_end:
                raise TimeoutError()
            part = resp.read1(min(65536, limit + 1 - len(data)))
            if not part:
                break
            data.extend(part)
            if len(data) > limit:
                raise Issue("too_large", "資料の容量が上限を超える。")
        if length and length.isdigit() and len(data) != int(length):
            raise Issue("network_error", "応答が途中で終了した。")
        return Response(200, bytes(data), hh)
    except (TimeoutError, socket.timeout):
        raise Issue("timeout", "応答待ちの制限時間を超えた。") from None
    except ssl.SSLError:
        raise Issue("tls_error", "TLS接続またはサーバー証明書を確認できない。") from None
    except (OSError, http.client.HTTPException, ValueError):
        raise Issue("network_error", "通信が完了しなかった。") from None
    finally:
        conn.close()


def retry_after(value: str) -> int:
    try:
        return max(0, int(value) if value.isdigit() else
                   int(parsedate_to_datetime(value).timestamp() - time.time()))
    except (ValueError, TypeError, OverflowError, OSError):
        return 0


class Client:
    """Serial fetcher. A denied origin is not retried in the current run."""
    def __init__(self, root: Path, delay: float = 1.5, timeout: float = 15,
                 max_bytes: int = 24000000, transport=request):
        self.root, self.delay, self.timeout = root, max(1., delay), timeout
        self.max_bytes, self.transport = max_bytes, transport
        self.robots, self.last, self.halted, self.interval = {}, {}, {}, {}
        self.deadline = float("inf")
        self.budget = 48
        self.sent = 0

    def start(self, *, deadline, limit):
        self.deadline, self.budget, self.sent = deadline, limit, 0

    def _time_left(self):
        return self.deadline - time.monotonic()

    @contextmanager
    def _lease(self, host):
        # Shared cache throttling also covers separate daily worker processes.
        folder = self.root / "throttle"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (folder / (digest(host) + ".lock")).open("a+") as f:
            if fcntl is not None:
                while True:
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if self._time_left() < .15:
                            raise Issue("time_limit", "待機時間の上限に達した。")
                        time.sleep(.1)
            f.seek(0)
            try:
                last = float(f.read(64))
            except ValueError:
                last = 0.
            interval = max(self.delay, self.interval.get(host, 0))
            pause = interval - min(time.time() - last,
                time.monotonic() - self.last.get(host, -1e10))
            if pause > 60:
                raise Issue("deferred", "巡回間隔の指定に従い次回に保留。")
            if max(0, pause) + .1 >= self._time_left():
                raise Issue("time_limit", "待機時間の上限に達した。")
            if pause > 0:
                time.sleep(pause)
            try:
                yield
            finally:
                self.last[host] = time.monotonic()
                f.seek(0)
                f.truncate()
                f.write(str(time.time()))
                f.flush()

    def halt(self, h: str, issue: Issue, wait: int = 0):
        self.halted[h] = issue
        seconds = max(wait, 3600 if issue.status in ("maintenance", "rate_limited") else 900)
        atomic_json(self.root / "cooldown" / (digest(h) + ".json"), {
            "until": time.time() + seconds, "status": issue.status, "http": issue.http})
        raise issue

    def _single(self, url, headers, limit, form=None):
        h = host_of(url)
        if h in self.halted:
            raise self.halted[h]
        if self.sent >= self.budget:
            raise Issue("limit", "1議会のHTTP要求上限に達した。")
        with self._lease(h):
            cd = load_json(self.root / "cooldown" / (digest(h) + ".json"))
            if isinstance(cd.get("until"), (int, float)) and cd["until"] > time.time():
                issue = Issue(cd.get("status", "blocked"), "前回の保守・制限等によりアクセスを保留中。", cd.get("http", 0))
                self.halted[h] = issue
                raise issue
            self.sent += 1
            try:
                r = self.transport(url, {"User-Agent": AGENT, "Accept-Encoding": "identity", **headers},
                                   limit, min(self.timeout, max(.1, self._time_left())), form)
            except Issue as issue:
                if issue.status in ("network_error", "timeout", "blocked", "tls_error"):
                    self.halted[h] = issue
                raise
            if r.status in (401, 403, 429, 503, 451) or "retry-after" in r.headers:
                status, note = {
                    429: ("rate_limited", "HTTP 429。要求回数が制限された。"),
                    503: ("unavailable", "HTTP 503。サービスを利用できない。保守の有無は未確認。"),
                }.get(r.status, ("blocked", "公開アクセスの制限または再試行指示あり。"))
                if r.status == 503 and any(re.search(
                     r"メンテナンス|保守作業|maintenance", r.data.decode(enc, "ignore"), re.I)
                     for enc in ("utf-8", "cp932")):
                    status, note = "maintenance", "HTTP 503。保守の表示を確認。"
                self.halt(h, Issue(status, note, r.status), retry_after(r.headers.get("retry-after", "")))
            return r

    def _policy(self, url):
        p = urlsplit(url)
        origin = p.scheme + "://" + p.netloc
        if origin not in self.robots:
            robots_url = origin + "/robots.txt"
            r = self._single(robots_url, {}, 500000)
            if r.status in (301, 302, 307, 308):
                loc = safe_url(r.headers.get("location", ""), robots_url)
                if loc != robots_url and host_of(loc) == p.hostname and loc.startswith("https:") and urlsplit(loc).path == "/robots.txt":
                    r = self._single(loc, {}, 500000)
            policy = RobotFileParser()
            if r.status in (404, 410):
                policy.allow_all = True
            elif r.status == 200:
                body = r.data.decode("utf-8-sig", "replace")
                if re.search(r"<(?:html|!doctype)|メンテナンス|保守作業", body[:1000], re.I):
                    self.halt(p.hostname, Issue("robots_unavailable", "robots.txt の内容を確認できない。", r.status))
                try:
                    policy.parse(body.splitlines())
                except (ValueError, TypeError, OverflowError):
                    self.halt(p.hostname, Issue("robots_unavailable", "robots.txt の規則を解析できない。", r.status))
                rate = policy.request_rate(AGENT)
                interval = max(policy.crawl_delay(AGENT) or 0, rate.seconds / max(rate.requests, 1) if rate else 0)
                self.interval[p.hostname] = max(self.interval.get(p.hostname, 0), interval)
            else:
                self.halt(p.hostname, Issue("robots_unavailable", "robots.txt の取得に失敗。", r.status))
            self.robots[origin] = policy
        if not self.robots[origin].can_fetch(AGENT, url):
            raise Issue("robots_denied", "robots.txt に従って取得を見送った。")

    def fetch(self, url, allowed, validators=None, form=None):
        u = safe_url(url)
        for _ in range(_MAX_REDIRECTS + 1):
            if host_of(u) not in allowed:
                raise Issue("out_of_scope", "入力または明示した許可先と異なるホスト。")
            try:
                self._policy(u)
            except Issue as issue:
                if issue.status not in ("robots_denied", "time_limit", "limit"):
                    self.halted[host_of(u)] = issue
                raise
            head = {}
            if validators and not form:
                for name in ("If-None-Match", "If-Modified-Since"):
                    val = validators.get(name, "")
                    if isinstance(val, str) and re.fullmatch(r"[ -~]{1,180}", val):
                        head[name] = val
            if form:
                head["Content-Type"] = "application/x-www-form-urlencoded"
            r = self._single(u, head, self.max_bytes, form)
            if r.status in (301, 302, 303, 307, 308):
                nxt = safe_url(r.headers.get("location", ""), u)
                if u.startswith("https:") and not nxt.startswith("https:"):
                    raise Issue("blocked", "HTTPSからHTTPへの転送を見送った。")
                if form is not None and r.status in (307, 308):
                    raise Issue("blocked", "検索フォームの再送を伴う転送を見送った。")
                form, validators, u = None, None, nxt
                continue
            if r.status not in (200, 304):
                raise Issue("http_error", "資料の取得に失敗した。", r.status)
            r.url = u
            return r
        raise Issue("blocked", "転送回数の上限に達した。")
