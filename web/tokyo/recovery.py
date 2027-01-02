"""Bounded, read-only recovery of official agenda sources. No script execution."""
from io import BytesIO
import re
from urllib.parse import urljoin, urldefrag
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from integrity import normalize, parse_html, table_session
from documents_scan import expand_table, read_pdf

AGENDA = re.compile("議案|採決|付議事件|議決|審議結果|会議結果|定例会|臨時会")
ARCHIVE = re.compile("会議録|議事録|議会だより|議会報|議会の記録|市会だより")
UNSAFE = re.compile("委員会|一般質問|請願|陳情|速報|審査報告|結果予定|録画|中継")


def coverage(ward, end):
    years = {s["url"]:s["year"] for s in ward["sources"]}
    counts = dict.fromkeys(range(end-5, end+1), 0)
    for b in ward["bills"] + ward.get("titleIndex", []):
        year = years[b["source"]]
        if year in counts:
            counts[year] += 1
    return counts


def sparse(ward,count):
    return count <= (100 if ward.get("code","").endswith("000") else 9)


def gaps(ward, end):
    # A low count is a reason to look again, never evidence of missing bills.
    return {year for year, count in coverage(ward, end).items() if sparse(ward,count)}


def rotation(code,ordinal):
    return ordinal+(int(code[:2]) if code.endswith("000") else int(code))


def targets(ward, end, ordinal):
    """Check sparse prior years on staggered 4-day prefecture and 28-day local cycles."""
    counts = coverage(ward,end)
    rotate = rotation(ward["code"],ordinal) % (4 if ward["code"].endswith("000") else 28) == 0
    return {y for y,n in counts.items() if not n or (rotate and y < end and sparse(ward,n))}


def alternatives(soup, base):
    # Only literal HTTP links. Ignore expressions, forms, event code and arbitrary scripts.
    for a in soup.select("a[href],a[data-href],button[data-url],option[value],a[onclick]"):
        label = normalize(a.get_text(" ", strip=True))
        if not 2 <= len(label) <= 160 or UNSAFE.search(label):
            continue
        if not (AGENDA.search(label) or ARCHIVE.search(label)):
            continue
        target = a.get("data-href") or a.get("data-url") or a.get("value") or a.get("href","")
        if target.startswith(("javascript:", "#")) or not target:
            m = re.fullmatch(r"""(?:javascript:)?(?:window\.)?location(?:\.href)?\s*=\s*['"]([^'"\s]+)['"];?""",
                             a.get("onclick") or target)
            if not m:
                continue
            target = m[1]
        if re.match(r"(?:https://|/|\.{1,2}/|[\w.-]+(?:/|\.(?:html?|pdf|xlsx|docx|php|asp)))", target, re.I):
            yield urldefrag(urljoin(base, target)).url, label


def office(data):
    """Accept simple OOXML only. Never resolve relationships or evaluate formulas."""
    with ZipFile(BytesIO(data)) as z:
        items = z.infolist()
        if (len(items)>250 or sum(i.file_size for i in items)>12_000_000
                or len(set(z.namelist()))!=len(items)
                or any(i.filename.endswith((".bin",".xlsm")) for i in items)):
            raise ValueError("unsafe office archive")

        def xml(name):
            raw = z.read(name)
            if b"<!" in raw or b"\x00" in raw:
                raise ValueError("unsafe XML")
            root = ET.fromstring(raw)
            for node in root.iter():
                node.tag = node.tag.split("}")[-1]
            return root

        def text(node):
            return normalize("".join(t.text or "" for t in node.iter("t")))

        if "word/document.xml" in z.namelist():
            root = xml("word/document.xml")
            if any(t.tag in {"vMerge","gridSpan","del","ins","instrText","altChunk","fldSimple","drawing"} for t in root.iter()):
                raise ValueError("complex document")
            tables = root.findall("./body/tbl")
            if len(tables)!=1 or len(root.findall(".//tbl"))!=1:
                raise ValueError("multiple tables")
            title = " ".join(text(p) for p in root.findall("./body/p"))
            rows = [[text(c) for c in tr.findall("tc")] for tr in tables[0].findall("tr")]
        else:
            sheets = [n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml",n)]
            if len(sheets)!=1:
                raise ValueError("multiple sheets")
            root = xml(sheets[0])
            if any(t.tag in {"f","mergeCell","drawing"} or t.get("hidden") in {"1","true"} for t in root.iter()):
                raise ValueError("complex sheet")
            strings = [text(i) for i in xml("xl/sharedStrings.xml").findall("si")] if "xl/sharedStrings.xml" in z.namelist() else []
            rows = []
            for row in root.findall("./sheetData/row"):
                cells = []
                for cell in row.findall("c"):
                    if len(cells)>=26 or not re.fullmatch(chr(65+len(cells))+r"\d+",cell.get("r","")):
                        raise ValueError("spreadsheet gap")
                    kind = cell.get("t","n")
                    v = cell.findtext("v","")
                    if kind == "s" and v.isdecimal():
                        value = strings[int(v)]
                    elif kind == "inlineStr":
                        value = text(cell)
                    elif kind == "n" and v.isdecimal():
                        value = v
                    else:
                        raise ValueError("unsupported cell")
                    cells.append(value)
                if cells:
                    rows.append(cells)
            title = " ".join(rows.pop(0)) if rows else ""
        if not rows or not 2<=len(rows)<=601 or not AGENDA.search(title) or UNSAFE.search(title):
            raise ValueError("unverified document")
        return dict(title=title,tables=[rows],office=True)


def source(body, url, label):
    if body.startswith(b"%PDF"):
        return dict(url=url,pdf=True,**read_pdf(body,label)), []
    if body.startswith(b"PK\x03\x04"):
        return dict(url=url,**office(body)), []
    if not re.search(br"</html\s*>",body,re.I):
        raise ValueError("incomplete HTML")
    soup = parse_html(body)
    links = list(alternatives(soup,url))
    title = normalize(soup.title.text) if soup.title else ""
    tables = [t for t in soup.select("table") if not t.find("table") and re.search("議案|件名|議事事件",t.get_text())]
    if not tables or not title or UNSAFE.search(title):
        return None, links
    return dict(url=url,title=title,heading=[normalize(h.text) for h in soup.select("h1,h2")],
                captions=[normalize(t.caption.text) for t in tables if t.caption],
                more=any(normalize(a.text) in ("次へ","次のページ","次ページ") for a in soup.select("a[href]")),
                tables=[expand_table(t) for t in tables],table_sessions=[table_session(t) for t in tables]), links


def same_meeting(label, page):
    from integrity import MEETING
    if page.get("more") or page.get("pdf") or not page.get("tables"):
        return False
    title = normalize(page.get("title",""))
    if title != normalize(label) or UNSAFE.search(title):
        return False
    sessions = set(m[0] for m in MEETING.finditer(title))
    return len(sessions)==1 and all(not s or s in sessions for s in page.get("table_sessions",[]))
