"""Common guards for the crawler, archived records and static export."""
import json
import re
import unicodedata
from bs4 import BeautifulSoup

YEAR = r"(?:令和(?P<era>[0-9]{1,2})|(?P<western>20[0-9]{2}))年"
MEETING = re.compile(YEAR + r"(?:第\d+回[^年月第]{0,18}?|\d+月)(?:定例会|臨時会|定例議会|臨時議会|通常会議|(?<=月)会議)")
DATE = re.compile(YEAR + r"(?P<month>\d{1,2})月\d{1,2}日")


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def year_of(match):
    return int(match["western"]) if match["western"] else 2018 + int(match["era"])


def clean_text(value):
    if "\ufffd" in value or "\x00" in value:
        raise ValueError("broken encoding")
    return value


def parse_html(body):
    # Prefer strict UTF-8 and honor legacy Japanese declarations including
    # Windows extensions for Roman numerals, which Shift_JIS alone rejects.
    charset = re.search(br'charset\s*=\s*["\x27]?([\w.-]+)', body[:4096], re.I)
    name = charset[1].decode("ascii").lower().replace("-", "_") if charset else ""
    legacy = {"shift_jis": "cp932", "sjis": "cp932", "windows_31j": "cp932",
              "cp932": "cp932", "x_sjis": "cp932", "euc_jp": "euc_jp",
              "iso_2022_jp": "iso2022_jp"}
    for codec in dict.fromkeys([legacy.get(name, "utf-8-sig"), "utf-8-sig"] +
                               ([] if name else ["cp932"])):
        try:
            text = body.decode(codec)
        except UnicodeDecodeError:
            continue
        return BeautifulSoup(clean_text(text), "html.parser")
    raise ValueError("undecodable HTML")


def table_session(table):
    """Only use evidence in the caption or immediate introductory block."""
    labels = [table.caption.get_text()] if table.caption else []
    for node in table.find_all_previous(["h2", "h3", "h4", "p", "table"], limit=3):
        if node.name == "table":
            break
        labels.append(node.get_text())
        if node.name == "h2":
            break
    if any(re.search(r"委員会|委員長|速報|審査報告|結果(?:表)?(?:予[定想]|\(案\))|(?:全|合計)\d+件",
                     normalize(label)) for label in labels):
        raise ValueError("qualified or counted table requires review")
    sessions = {m[0] for label in labels for m in MEETING.finditer(normalize(label))}
    if len(sessions) > 1:
        raise ValueError("conflicting table sessions")
    return next(iter(sessions), "")


def validate(ward, fiscal=False):
    clean_text(json.dumps(ward, ensure_ascii=False))
    if covered_candidates(ward):
        raise ValueError("duplicate confirmed title")
    sources = {s["url"]: s for s in ward["sources"]}
    for bill in ward["bills"]:
        year = bill["year"]
        if sources[bill["source"]]["year"] != year:
            raise ValueError("source year conflict")
        session = normalize(bill["session"])
        years = {year_of(m) for m in MEETING.finditer(session)}
        date = DATE.match(normalize(bill.get("result", "")))
        if fiscal:
            continue  # A fiscal meeting can fall in either adjacent calendar year.
        if years and years != {year}:
            raise ValueError("meeting year conflict")
        # A later decision can legitimately carry over from a named session.
        if date and year_of(date) != year and (not years or year_of(date) < year):
            raise ValueError("unresolved decision year")


def split_sessions(page):
    """Split only fully attributed tables. Never carry a guessed year across tables."""
    from urllib.parse import quote, urldefrag
    labels = page.get("table_sessions", [])
    if not labels or not any(labels):
        return [page]
    tables = page["tables"]
    if len(labels) != len(tables):
        raise ValueError("missing session evidence")
    distinct = set(labels)
    if len(distinct) == 1:
        return [dict(page, captions=[*page.get("captions", []), labels[0]])]
    if "" in distinct or page.get("more"):
        raise ValueError("incomplete table sessions")
    context = " ".join([page.get("title",""), *page.get("heading",[]), *page.get("captions",[])])
    if re.search(r"委員|速報|審査報告|予[定想]|\(案\)|(?:全|合計)\d+件", normalize(context)):
        raise ValueError("ambiguous multi-session page")
    explicit = {m[0] for m in MEETING.finditer(normalize(context))}
    if not explicit.issubset(distinct):
        raise ValueError("unmatched session")
    parts = []
    for label in dict.fromkeys(labels):
        if not MEETING.fullmatch(label):
            raise ValueError("invalid table session")
        part = dict(page, title=label+"議案一覧", heading=[], captions=[],
                    url=urldefrag(page["url"]).url+"#:~:text="+quote(label),
                    tables=[t for t,s in zip(tables, labels) if s == label])
        parts.append(part)
    return parts


def covered_candidates(ward):
    """Identify a candidate already represented by the same numbered session bill."""
    if not ward.get("titleIndex") or not ward["bills"]:
        return []
    sources = {s["url"]: s for s in ward["sources"]}

    def identity(bill):
        source = sources[bill["source"]]
        matches = set(m[0] for m in MEETING.finditer(normalize(source["title"])))
        if len(matches) != 1 or not bill["number"]:
            return None
        return (source["year"], matches.pop(), bill["number"], bill["name"])

    confirmed = {identity(b) for b in ward["bills"]} - {None}
    return [c for c in ward.get("titleIndex", []) if identity(c) in confirmed]
