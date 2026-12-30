"""Title recovery for dated council PDF registers with wrapped or vertical cells."""
from collections import defaultdict
from datetime import date
import re

from archive_titles import explicit_year
from gap_pdf import REFUSE, _safe
from integrity import normalize, MEETING, year_of

BILL = r"(?:議員提出議案|委員会提出議案|(?:市長|町長|村長|知事)提出議案|議案|市議|町議|村議|県議|議|発議)第\d{1,4}号|(?:追|定県|臨県)?第\d{1,4}号議案"
NUMBER = re.compile(BILL)
DAY = re.compile(r"(?:令和(\d+)年|(20\d\d)年)(\d+)月(\d+)日|R(\d+)\.(\d+)\.(\d+)")
RIGHT = re.compile(r"(?:令和\d+年|20\d{2}年)?\d{1,2}月\d{1,2}日|R\d{1,2}\.\d{1,2}\.\d{1,2}|(?:原案)?(?:可決|否決|同意|認定|承認)(?=[○〇●×欠-]{3})")
SEPARATOR = re.compile(rf"(?:{BILL}|(?:同意|諮問|承認|報告|発議|決議|認定)第\d+号)")
REJECT = re.compile("審議会|協議会|白書|組合管理者|委員会会議記録|会報|だより|発行|提案予定|日程予定|付議予定|模擬|一部抜粋|非公式|のみ掲載|議案に対する")
LABELS = {"件名", "議案件名", "議決事件名", "議案名", "議題名", "議案題名", "題名", "事件名", "議件名"}
NUMBERS = {"番号", "事件番号", "議案番号", "議題番号", "議案等番号", "提案番号"}


def _year(stamp):
    match = DAY.fullmatch(stamp)
    if not match:
        return
    era, western, m, d, short, sm, sd = match.groups()
    try:
        return date(int(western) if western else 2018 + int(era or short),
                    int(m or sm), int(d or sd)).year
    except ValueError:
        return


def _grids(page, raw, layout):
    for table in page.get("grids", []):
        spec = None
        for cells in table:
            cells = [normalize(x or "") for x in cells]
            ids = [i for i, x in enumerate(cells) if x in NUMBERS]
            titles = [i for i, x in enumerate(cells) if x in LABELS]
            days = [i for i, x in enumerate(cells) if x in {"議決年月日", "議決日", "採決日", "採決年月日"}]
            if ids or titles:
                spec = None
                if len(ids) == len(titles) == 1 and len(days) <= 1:
                    spec = ids[0], titles[0], days, len(cells)
                continue
            if not spec or spec[3] != len(cells):
                continue
            a, b, dates, _ = spec
            number, name = cells[a], cells[b]
            if not NUMBER.fullmatch(number) or not name:
                continue
            stamp = cells[dates[0]] if dates else ""
            # One reading must preserve the pair, and both must preserve
            # the exact identity of the bill and the complete grid title.
            if number + name not in raw and number + name not in layout:
                continue
            if not all(number in text and name in text for text in (layout, raw)):
                continue
            if number + name not in raw and not (stamp and number + stamp in raw):
                continue
            if stamp and DAY.fullmatch(stamp) and not (number + name + stamp in raw or
                    number + stamp in raw or number + name + stamp in layout):
                continue
            yield number, name, stamp


def _entries(raw, layout, heading):
    register = re.search(r"付議事件一覧|議案目次|目次|議案番号件名|議案一覧|提出議案|番号件名|議案件名", heading)
    table = re.search("議決|採決|審議結果|議案の結果|会議の結果|会議結果|議決年月日", heading)
    if not (register or table):
        return
    # In a signed vote matrix the header already identifies the entries as bills.
    # Require a full number, title and calendar date together in both readings.
    if ("議決結果一覧表【議案】" in heading and "番号案件名" in heading
            and re.search(r"定例会|臨時会",heading)):
        for m in re.finditer(r"(第\d{1,4}号)([^○×◎。]{5,160}?)(R\d{1,2}\.\d{1,2}\.\d{1,2})(?=(?:原案)?(?:可決|否決|同意|承認|認定)|[○〇×]{2})",raw):
            number,name,stamp=m.groups()
            if (raw.count(number)==layout.count(number)==1 and m[0] in layout
                    and not re.search(r"第\d+号|賛成|反対|議長",name)):
                yield number,name,stamp
    # A report may repeat the same number and title in a committee referral
    # appendix. Require the identical pair in the result and the appendix.
    if "議案番号件名議決年月日議決結果" in layout[:800] and "議会結果報告書" in heading:
        for m in re.finditer(r"(議案第\d{1,4}号)([^。○×]{5,170}?)(令和\d{1,2}年\d{1,2}月\d{1,2}日)(?=(?:原案)?(?:可決|否決|承認|同意|認定))",raw):
            number,name,stamp=m.groups()
            if (raw.count(number)==layout.count(number)==raw.count(number+name)==2
                    and not NUMBER.search(name) and number+name in layout
                    and number+stamp in layout and _year(stamp)):
                yield number,name,stamp
    # Use raw PDF order for columns. Accept individual rows only if the
    # number and title are also together in the physical layout, or if the
    # number has landed inside a wrapped cell and removing it restores that
    # exact title at the same location. Never link unrelated nearby columns.
    for match in NUMBER.finditer(raw[:36000]):
        n = match[0]
        if match.start() and raw[match.start()-1] in "委員発議認会案提出長追":
            continue
        tail = raw[match.end():match.end()+250]
        if register:
            border = SEPARATOR.search(tail)
            if border:
                name = tail[:border.start()]
                if n + name + border[0] in layout:
                    yield n, name, ""
            dots = re.search(r"(?:[.…・·]{2,})?\d{1,3}(?=(?:議員提出|委員会提出|議案|追?第|議第))", tail)
            if dots:
                name = tail[:dots.start()]
                if raw.count(n + name) == 2 and n + name in layout:
                    yield n, name, ""
        if table:
            right = RIGHT.search(tail)
            if not right:
                continue
            name = tail[:right.start()]
            if not name or NUMBER.search(name) or raw.count(n) != 1 or len(name) > 180:
                continue
            stamp = right[0]
            suffix = tail[right.start():right.start()+70]
            if not re.match(r"(?:(?:令和\d+年|20\d{2}年)?\d+月\d+日|R\d+\.\d+\.\d+)?(?:原案)?(?:可決|否決|同意|承認|認定)", suffix):
                continue
            if layout.count(n) != 1:
                # Vertical bill identifier. Require the same date, disposition,
                # title and both literal number fragments in one physical row.
                if not n.startswith("議案第") or not _year(stamp):
                    continue
                decision = re.match(r"(?:原案)?(?:可決|否決|承認|同意|認定)", tail[right.end():])
                if not decision:
                    continue
                flat_day = stamp.split("年", 1)
                num = n[2:]
                for k in range(len(name)+1):
                    lhs, rhs = name[:k], name[k:]
                    if ("議案" + lhs + stamp + decision[0] + num + rhs in layout or
                            len(flat_day) == 2 and
                            "議案" + lhs + flat_day[0]+"年"+decision[0]+num+rhs+flat_day[1] in layout):
                        yield n, name, stamp
                        break
                continue
            before, after = layout.split(n)
            before, after = before[-220:], after[:220]
            if after.startswith(name + stamp):
                yield n, name, stamp
            elif after.startswith(stamp):
                # Number and vote are centred between two lines of a title.
                # Some grids centre the identifier between two title lines,
                # with the decision on the first line and the tally on the second.
                match = re.match(r"(?:原案)?(?:可決|否決|承認|同意|認定)",tail[right.end():])
                if match and _year(stamp) and "議案番号件名議決年月日議決結果" in layout[:800]:
                    if any(before.endswith(name[:k]+match[0]) and
                           after.startswith(stamp+name[k:]+"(") for k in range(1,len(name))):
                        yield n,name,stamp
                        continue
                voting = re.match(rf"{re.escape(stamp)}(?:原案)?(?:可決|否決|同意|認定|承認)?(?:全員賛成|賛成多数|全会一致)?[○〇●×欠-]*", after)
                rest = after[voting.end():]
                if any(before.endswith(name[:i]) and rest.startswith(name[i:])
                       for i in range(1, len(name))):
                    yield n, name, stamp


def extract(page, ward):
    if (page.get("method") != "text" or not page.get("pdf") or page.get("more")
            or not page.get("url", "").startswith("https://") or not ward.get("name")):
        return
    count = page.get("pageCount", 0)
    if type(count) is not int or not 1 <= count <= 120:
        return
    for value in (page.get("text", ""), page.get("rawOrder", "")):
        if (not value or value.count("\f") != count or len(value) > 800000
                or not value.rstrip(" \r\n").endswith("\f") or re.search(r"�|\x00|\(cid:", value)):
            return
    raw = normalize(page["rawOrder"])
    layout = normalize(page["text"])
    label = normalize(page.get("label", ""))
    header = layout[:260]
    if REFUSE.search(label + header) or REJECT.search(label + header):
        return
    local = normalize(ward["name"])
    if not local or local not in layout:
        return
    if any(owner != local and not owner.endswith(local)
           for owner in re.findall(r"(?:令和\d+年(?:第\d+回|\d+月)?|第\d+回)([一-龥ぁ-んァ-ヶ]{1,12}[都道府県市区町村])議会", header)):
        return
    if not re.search("議決|採決|議案|定例会|臨時会|付議事件", header):
        return
    # Years inside a description can refer to a different session. Stop
    # before column headings or any of the report / approval rows.
    heading = re.split(r"議案等?番号|議決番号|番号件名|議題番号|議案名|市認第|(?:承認|諮問|報告|認定)第\d+号", header, 1)[0]
    years = explicit_year(NUMBER.split(heading, 1)[0])
    if len(years) > 1:
        return
    header_year = bool(years)
    findings = defaultdict(set)
    for n, name, stamp in [*_grids(page, raw, layout), *_entries(raw, layout, header)]:
        stamp_year = _year(stamp)
        if DAY.fullmatch(stamp) and not stamp_year:
            return
        if not header_year and not stamp_year:
            continue
        if stamp_year and stamp in raw and (stamp in layout or
                ("年" in stamp and all(token in layout for token in stamp.split("年", 1)))):
            years.add(stamp_year)
        if len(years) > 1:
            return
        if not years or (stamp_year and stamp_year not in years):
            continue
        if _safe(name, next(iter(years))) and not re.search(r"報告第|告示|〔|◎|議案名|添付|提案日|提出日", name):
            findings[n].add(name)
    if len(years) != 1 or not explicit_year(label) <= years:
        return
    year = years.pop()
    if any(year_of(m) != year for m in MEETING.finditer(layout)):
        return
    if not findings or len(findings) > 400 or any(len(names) != 1 for names in findings.values()):
        return
    meetings = {m[0] for m in MEETING.finditer(header)}
    session = next(iter(meetings)) if len(meetings) == 1 else f"{year}年議会資料"
    return dict(year=year, url=page["url"], session=session,
                rows=[[n, next(iter(names)), ""] for n, names in findings.items()])
