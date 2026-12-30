"""HTML records, discovery and conservative Japanese evidence matching."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urljoin, urlsplit, urlencode

from lxml import etree, html

from .facilities import passages
from .network import Issue, host_of, provider, safe_url

TERMS = ("附帯決議", "付帯決議")
PORTAL = "独立会議録検索"
# Ordered for pages whose breadcrumb also contains the generic word 議会.
TOPICS = (
    ("付帯決議", r"[附付][帯帶](?:決議|意見)|帯決議|決議を[付附]|決議案"),
    ("議会だより・別冊", r"議会(?:だより|たより|報|広報|通信|ニュース)|ぎかいだより|広報[紙誌]|広報[市町村区]|広報.{0,6}(?:議会|別冊)|別冊|臨時号|特集号|gikaidayori|gikai_dayori"),
    ("議員提出議案", r"(?:議会|議員|委員会)(?:からの)?提出|議員発議|発議(?:案|書|第)|議発|議員提案|議案書|giin.teishutsu"),
    ("議決・採決結果", r"議決|採決|議案.{0,9}結果|議案一覧|審議状況|賛否|表決|議会の結果|議事日程|会期日程|採否|giketsu|giketu|shingi.?kekka|gikan|gi[ak]n"),
    ("委員会・審査報告", r"(?:委員長|委員会|審査|調査)(?:の)?報告|(?:予算|決算|常任|特別|議会運営|請願|総務|建設|厚生).{0,8}委員会|委員会|審査結果|分科会|shinsa|iinkai"),
    ("録画目次", r"議会中継|録画|映像|配信一覧|動画目次|議会映像|gikai.?tv|gikai.?live|video.?search|broadcasting"),
    (PORTAL, r"(?:議事録|会議録|議会録|本会議|会議).{0,6}検索|詳細検索|全文検索|検索システム|g[0-9]{2}v_search|/voices/|/voiweb[.]exe|msearch[.]cgi"),
    ("会議録", r"会議録|議事録|会議の記録|議会の記録|議会録|記録集|議事概要|委員会記録|速記録|議事要旨|kaigiroku|gijiroku|honkaigi"),
    ("議会案内", r"議会|定例会|臨時会|議案|本会議|議事|議決|会期|議事課|議会事務局|gikai|teirei|ringi|assembly|council|gijika"),
)
_SKIP = re.compile(
    r"(?:[.](?:jpe?g|gif|webp|png|svg|css|js|json|xml|mp4|mp3|m3u8|wmv|zip|mov|avi|flv|ico|gz|pdf[.]exe)(?:$|[?]))|"
    r"議会交際費|議員報酬|意見募集|選挙管理|教育委員会|農業委員会|公募|採用情報|マイページ|"
    r"サイト内検索|翻訳|点字|音声読み上げ|シェアする|政治倫理審査会|傍聴の手続", re.I)
_CONTEXT = re.compile(
    r"令和[元0-9]+(?:年|年度)|20[2-9][0-9]|第[0-9]+[号回]|(?:[1-9]|1[012])月|次の(?:[0-9]+件|ページ)|"
    r"会議|日程|全文|付録|附録|目次|記事|^PDF|ダウンロード|最終日|閉会|閉議|(?:第|その)[0-9]+日目|"
    r"予算|決算|会期末|[0-9]+ページ|全体版|一括版|議事|概要|詳細|こちら|バックナンバー|過去の|報告",
    re.I)
_MATCH = re.compile(
    r"[附付]帯(?:の|する|に係る|しての)?(?:決議(?:案|書)?|意見|条件)|"
    r"議決帯[附付]|(?<![附付])帯決議|決議(?:案)?[をが][附付](?:す|し|さ|け|き|く)|"
    r"(?:予算|決算|認定|条例|議案第[0-9]+号)に対する決議(?:案)?")
_UNCERTAIN = (
    ("他機関の可能性", r"国会|衆議院|参議院|衆参|[法律]案|法律|法改正|国の|審議会|協議会|答申|選定委員会"),
    ("手続・仮定の可能性", r"場合|仮に|もし|提出したい|提案したい|議事について|検討し|すべき|否か"),
    ("委員会への言及", r"委員会|分科会|委員長"),
    ("本会議への言及", r"本会議|定例会"),
    ("可決語あり", r"可決|採択|賛成多数|全員賛成|挙手全員|起立多数"),
    ("否決語あり", r"否決|不採択|賛成少数|起立少数|挙手少数"),
)
_REDACT = re.compile(
    r"https?://[^\s「」『』。、<>]+|[\w.+-]+@[\w.-]+[.][a-z]{2,}|"
    r"(?:access.?token|api.?key|token|password|signature|secret|session(?:id)?|code)\s*[:=]\s*[^\s、。<>]{3,}|"
    r"(?<![A-Za-z0-9])[A-Za-z0-9_=-]{42,}", re.I)


def clean(text: str, limit: int = 180) -> str:
    return _REDACT.sub("［省略］", " ".join(text.split()))[:limit]


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("帶", "帯")
    return re.sub(r"[\s\u00ad\u200b-\u200f\u2060\ufeff]+", "", text)


def candidates(text: str, page: int | None = None, method: str = "HTML",
               max_hits: int = 24) -> list[dict]:
    """Return leads only. Never infer a vote, date or institutional author."""
    value = normalize(text)
    original = normalize_without_spacing(text)
    hits = []
    for match in _MATCH.finditer(value):
        a, b = match.span()
        snippet = value[max(0, a - 95):b + 115]
        word = match.group()
        flags = [tag for tag, expression in _UNCERTAIN if re.search(expression, snippet)]
        if "意見" in word or "条件" in word:
            flags.append("意見・条件を決議と区別")
        if "案" in word:
            flags.append("議案段階の可能性")
        if word.startswith("帯決議") or word.startswith("議決帯") or word not in original:
            flags.append("分割・逆順表記")
        if "OCR" in method.upper():
            flags.append("画像原本との照合が必要")
        hits.append(dict(topic="付帯決議", page=page, term=word, excerpt=clean(snippet, 228),
                         flags=flags, method=method))
        if len(hits) >= max_hits:
            break
    for word, snippet in passages(value):
        if len(hits) >= max_hits:
            break
        flags = ["対象施設・議案の同一性を確認"]
        if "OCR" in method.upper():
            flags.append("画像原本との照合が必要")
        hits.append(dict(topic="公共施設", page=page, term=word,
                         excerpt=clean(snippet, 210), flags=flags, method=method))
    return hits


def normalize_without_spacing(text: str) -> str:
    """Keep line breaks to identify vertically typeset terms."""
    return unicodedata.normalize("NFKC", text).replace("帶", "帯")


def classify(label: str, url: str = "", fallback: str = "") -> str:
    text = normalize(label[:360])
    path = urlsplit(url).path[-200:]
    for subject in (text, path):
        for kind, pattern in TOPICS:
            if re.search(pattern, subject, re.I):
                return kind
    if url and provider(host_of(url)):
        return PORTAL
    return fallback


def decode(data: bytes, content_type: str = "") -> str:
    info = content_type + " " + data[:1800].decode("ascii", "ignore")
    enc = re.search(r"""charset\s*=\s*["']?([A-Za-z0-9_-]+)""", info, re.I)
    aliases = {
        "utf8": "utf-8-sig", "utf-8": "utf-8-sig", "windows-31j": "cp932",
        "shift_jis": "cp932", "shift-jis": "cp932", "sjis": "cp932", "euc-jp": "euc_jp",
        "iso-2022-jp": "iso2022_jp",
    }
    first = aliases.get(enc.group(1).lower()) if enc else None
    for codec in (first, "utf-8-sig", "cp932", "euc_jp"):
        if codec:
            try:
                return data.decode(codec)
            except UnicodeDecodeError:
                pass
    return data.decode(first or "utf-8", "replace")


def _form_values(f) -> dict:
    permitted = re.compile(r"^(?:ACT|Sflg|TITL|s_type|smode|SORT|FBKEY\d|FBCHK|"
                           r"FBMODE\d|KGTP|KTYP|NAMES\d|YAKUS\d|FYY|FMM|FDD|TYY|TMM|TDD)$", re.I)
    return {k: v for k, v in f.form_values()
            if permitted.fullmatch(k) and re.fullmatch(r"[0-9, -]{0,36}|AND|OR|SYNONYM", v or "")}


def voices_form(doc, url):
    """Only a public, same-path VOICES search form. Submit no user or session fields."""
    path = urlsplit(url).path
    if not re.search(r"/g0[78]v_search[.]asp$", path, re.I):
        return None
    for form in doc.forms:
        if (form.get("method", "").lower() != "post" or
                not form.xpath('.//input[@name="FBKEY1"]') or
                form.xpath('.//input[@type="password" or @type="file"]')):
            continue
        try:
            action = safe_url(form.get("action") or url, url)
        except Issue:
            continue
        if action.split("?")[0] != url.split("?")[0]:
            continue
        try:
            values = _form_values(form)
        except (TypeError, ValueError, KeyError):
            continue
        values.update(ACT="100", Sflg="100" if "g08v" in path.lower() else "1")
        return values
    return None


def form_data(params: dict, word: str) -> bytes:
    if word not in TERMS:
        raise Issue("unsupported", "公開会議録検索の対象語を確認できない。")
    return urlencode({**params, "FBKEY1": word}, encoding="cp932").encode("ascii")


def document(data: bytes, url: str, content_type: str, fallback: str) -> dict:
    text = decode(data, content_type)
    try:
        parser = html.HTMLParser(no_network=True, recover=True)
        doc = html.document_fromstring(re.sub(r"<[?]xml[^>]*>", "", text), parser=parser)
    except (etree.Error, ValueError, TypeError):
        raise Issue("unsupported", "HTML本文を解釈できない。") from None
    etree.strip_elements(doc, "script", "style", "template", "noscript", with_tail=False)
    title = clean(" ".join(doc.xpath("//title/text() | //h1[1]//text()")))
    full = " ".join(doc.itertext())
    compact = normalize(full)
    if (re.search(r"メンテナンス中|システムメンテナンスのお知らせ|保守作業中|maintenance", title, re.I)
            or (len(compact) < 1800 and re.search(
                r"(?:ただいま|現在).{0,24}(?:メンテナンス|保守作業)|"
                r"システムメンテナンス(?:中|のため)|メンテナンス(?:中|のため).{0,35}(?:停止|利用)", compact))):
        raise Issue("maintenance", "公式ページに保守・メンテナンスの表示あり。", 200)
    if doc.xpath('//input[@type="password"]') or re.search("アクセス拒否|認証が必要|Access Denied|CAPTCHA", title, re.I):
        raise Issue("blocked", "ログイン・認証またはアクセス制限が表示された。", 200)
    kind = classify(title, url, fallback)
    base = url
    bases = doc.xpath("//base/@href")
    if bases:
        try:
            candidate = safe_url(bases[0], url)
            if host_of(candidate) == host_of(url):
                base = candidate
        except Issue:
            pass
    links, ignored = {}, 0
    for node in doc.xpath("//a[@href or @onclick] | //iframe[@src] | //frame[@src] | //meta[@http-equiv]"):
        tag = node.tag.lower()
        frame = tag in ("frame", "iframe", "meta")
        ref = (node.get("src") or node.get("href") or "").strip()
        label = clean(" ".join(list(node.itertext()) + node.xpath(".//img/@alt") + [node.get("title", "")]), 125)
        if tag == "meta":
            if node.get("http-equiv", "").lower() != "refresh":
                continue
            m = re.match(r"""\s*\d+\s*;\s*url\s*=\s*['"]?([^'"]+)""",
                         node.get("content", ""), re.I)
            if not m:
                continue
            ref = m.group(1).strip()
        # Extract a literal published link from VOICES markup. Never execute JS.
        if node.get("onclick") and (not ref or ref.lower().startswith(("javascript:", "#"))):
            m = re.search(r"""winopen\(\s*['"](voiweb[.]exe[?][^'"<>]+)['"]""",
                          node.get("onclick"), re.I)
            if m:
                ref = m.group(1)
        if not ref or ref.startswith("#") or _SKIP.search(ref) or _SKIP.search(label):
            continue
        try:
            target = safe_url(ref, base)
        except Issue:
            if frame or classify(label):
                ignored += 1
            continue
        if target == url:
            continue
        path = urlsplit(target).path
        if tag == "iframe" and not (host_of(target) == host_of(url) or provider(host_of(target)) or classify(label)):
            continue
        subject = classify(label, target)
        if frame and not subject:
            subject = fallback or kind or "会議録"
        if not subject and kind and (_CONTEXT.search(normalize(label))
                or path.lower().endswith(".pdf")):
            subject = kind
        if not subject:
            continue
        if not label:
            label = "転送先" if tag == "meta" else "本文フレーム" if frame else ""
        if len(links) >= 1500:
            ignored += 1
            continue
        links[target] = dict(url=target, title=label, kind=subject, frame=frame)
    search = voices_form(doc, url)
    is_index = bool(search or kind == PORTAL or re.search(
        r"(?:検索の実行|検索実行|検索システム|会議日程一覧)", compact[:450]))
    # Keep search terms entered in the form and search result headings out of evidence.
    etree.strip_elements(doc, "header", "footer", "nav", "select", "textarea", "button", with_tail=False)
    body = " ".join(doc.xpath("//body//text()"))
    if len(normalize(body)) < 55 and len(compact) > 100 and not is_index:
        body = full
    result_set = "会議日程一覧" in compact[:200]
    hits = [] if result_set or search else candidates(body)
    notes = []
    if not body.strip() and not links:
        notes.append("本文が空、または動的な画面。")
    if ignored:
        notes.append("一時URL等のため自動追跡を見送ったリンクあり。")
    if is_index and not search:
        notes.append("検索結果・検索範囲の確認が必要。")
    if "�" in body and body.count("�") > max(len(body) // 50, 3):
        notes.append("文字化けの可能性あり。")
    return dict(title=title, kind=kind, method="HTML", hits=hits, notes=notes,
                chars=len(normalize(body)), links=list(links.values()), search=search,
                search_result=result_set)
