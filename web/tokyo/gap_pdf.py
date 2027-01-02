"""Recover discrete title-only entries from complete, dated council PDFs.

Do not infer a vote from the neighbouring column. References in speeches are
not agenda entries. Require a complete row in the physical layout and either
a matching reading in raw order or a second occurrence in the same document.
"""
from collections import defaultdict
from datetime import date
import re

from archive_titles import END, explicit_year, valid_name
from integrity import normalize, MEETING, year_of

NUMBER = r"(?:議案第\d{1,4}号|(?:定県|臨県)?第\d{1,4}号議案|(?:議|[一-龥]議)第\d{1,4}号)"
ORDER = r"(?:(?:追加)?日程)?第\d{1,3}[.、:]?|\d{1,3}[.、:]?"
ROW = re.compile(rf"(?:(?P<order>{ORDER}))?(?P<n>{NUMBER})◇?(?P<s>.{{5,210}})")
POST = re.compile(rf"(?:日程)?第\d{{1,3}}[.、:]?(.{{5,185}})\(({NUMBER})\)")
BOUNDARY = re.compile(rf"(?:日程)?第\d{{1,3}}(?![\d号回年月条項])|(?:{ORDER})?(?:{NUMBER}|(?:報告|諮問|承認|発議|同意|認定|請願|陳情|決議|議員提出議案)第\d+号)|(?:閉会|散会|出席議員|説明|質疑|討論|採決)$|\((?:質疑|討論|採決|説明|委員長報告)(?:・[^)]+)?\)$")
ACT = re.compile(r"(?:\((?:委員長報告|質疑・討論・採決|委員会付託)\))$")
DATE = r"(?:(?:令和\d{1,2}年|20\d{2}年)?\d{1,2}月\d{1,2}日|R\d{1,2}\.\d{1,2}\.\d{1,2})"
VOTE = r"(?:原案)?(?:可決|否決|同意|認定|承認|撤回|継続審査)"
RESULT = re.compile(rf"(?:(?:{DATE}){{1,2}}{VOTE}|{VOTE}{DATE}|{VOTE}(?=[○◯●◎△×欠-]{{3,}}|\((?:全員|多数)\)))(?:全員賛成|賛成全員|全会一致|賛成多数|\((?:全員|多数)\))?[○◯●◎△×欠-]*$")
REFUSE = re.compile(r"教育委員会会議|委員会(?:会議録|審査|議事録|会議記録)|協議会|広域連合議会|組合議会|議会だより|議会報|広報|速報|訂正前|未定稿|予定議案|議案募集|提出予定|上程予定|議案予定|模擬|こども議会|子ども議会|平成|昭和")
BAD = re.compile(rf"{NUMBER}|議決|議案番号|質疑|提案理由|委員長報告|採決|説明|付託|日程第|全員賛成|賛成多数|反対|[○◇◎×◆。※…·〃]|\.{{2}}|^[^一-龥ぁ-んァ-ヶA-Za-z「]|^(?:の|を|及び|に|から|が|する|について|並びに|[0-9])|令和\d+年(?!度)|\d+月\d+日|第\d+号(?!\))|(?:市長|町長|村長|知事)提出")
SESSION = re.compile(r"定例会|臨時会|定例議会|臨時議会|通常会議|本会議|議決結果|採決結果|審議結果|議案一覧|議事日程|提出議案|会議に付した(?:事件|案件)")
VOTES = re.compile(r"議決|採決結果|審議結果|議案概要|議決の結果")
INDEX = re.compile(r"目次|目録|議案番号件名|議案一覧|提出議案")
AGENDA = re.compile(r"議事日程|本日の会議に付した(?:事件|案件)|定例会会議録|臨時会会議録")


def _safe(name, year):
    return (valid_name(name) and END.search(name) and not BAD.search(name)
            and not any(abs(year - (int(n)+2018)) > 1
                        for n in re.findall(r"令和(\d+)年度", name)))


def extract(page, ward):
    if not page.get("pdf") or page.get("method") != "text" or page.get("more"):
        return
    if not page.get("url", "").startswith("https://") or not ward.get("name"):
        return
    text = page.get("text", "")
    raw = page.get("rawOrder", "")
    count = page.get("pageCount", 0)
    if type(count) is not int or not 1 <= count <= 120:
        return
    for stream in (text, raw) if raw else (text,):
        if (len(stream) > 800000 or stream.count("\f") != count
                or not stream.rstrip(" \r\n").endswith("\f")
                or any(c in stream for c in ("\ufffd", "\0"))):
            return
    header = normalize(text[:1100])[:240]
    label = normalize(page.get("label", ""))
    if REFUSE.search(header + label) or not SESSION.search(header):
        return
    # Only a calendar year printed in the document itself can date the meeting.
    years = explicit_year(re.split(NUMBER, header, 1)[0])
    if len(years) != 1 or not explicit_year(label).issubset(years):
        return
    year = next(iter(years))
    flat = normalize(text)
    if any(year_of(m) != year for m in MEETING.finditer(flat)):
        return
    local = normalize(ward["name"])
    if not local or local not in flat:
        return
    owners = re.findall(r"(?:令和\d+年度?(?:第\d+回|\d+月)?|第\d+回)(?:臨時会|定例会)?([一-龥ぁ-んァ-ヶ]{1,12}[都道府県市区町村])議会", header)
    # Also reject an explicit, different owner at the beginning of a line.
    for heading in text.splitlines()[:5]:
        if match := re.match(r"([一-龥ぁ-んァ-ヶ]{1,12}[都道府県市区町村])議会(?:定例会|臨時会|第|会議録|令和|議決|議事)", normalize(heading)):
            owners.append(match[1])
    if any(owner != local and not re.fullmatch(r".{1,6}[都道府県]" + re.escape(local), owner)
           for owner in owners):
        return
    other = normalize(raw).replace("◇", "")
    raw_lines = {normalize(s).replace("◇", "") for s in raw.splitlines() if s.strip()}
    if raw and not explicit_year(other[:200]).issubset(years):
        return

    agenda = AGENDA.search(flat[:1200])
    indexed = INDEX.search(header)
    votes = VOTES.search(header)
    rows = defaultdict(set)
    # Only parse the agenda, signed result table or front register. Never
    # mine the discussion after the roll call or presentation of the bill.
    area = text[:45000].rsplit("\n", 1)[0] if len(text) > 45000 else text
    if agenda:
        area = re.split(r"(?:[○◯◎]\s*議\s*長|出\s*席\s*議\s*員|開\s*会\s*宣\s*告\s*[\n\r]\s*[○◯])", area, 1)[0]
    lines = [normalize(line) for line in area.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        line = line.removeprefix("○")
        # A broken agenda line may be joined only up to the next item, with
        # exact corroboration of the combination from another PDF reading.
        if (agenda and i+2 < len(lines) and re.match(rf"(?:{ORDER})(?:{NUMBER})", line)
                and not BOUNDARY.match(lines[i+1]) and BOUNDARY.match(lines[i+2])
                and not lines[i+1].startswith(("(", "○", "※", "・"))
                and not END.search(line) and line + lines[i+1] in other):
            line += lines[i+1]
            i += 1
        if len(line) > 250:
            continue
        nxt = lines[i+1].removeprefix("○") if i+1 < len(lines) else ""
        # Some schedules put (議案第N号) on a separate line after the title.
        if agenda and raw:
            post = POST.fullmatch(line + nxt) if nxt.startswith("(") else POST.fullmatch(line)
            if post and _safe(post[1], year) and post[0] in other:
                rows[post[2]].add(post[1])
                continue
        match = ROW.fullmatch(line)
        if not match:
            continue
        order, number, value = match.groups()
        result = RESULT.search(value) if votes else None
        if result:
            name = value[:result.start()]
            if not explicit_year(result[0]).issubset(years):
                return
            for stamp in re.findall(DATE, result[0]):
                fragment = re.split(r"年|^R\d+\.", stamp)[-1].replace("月", ".").rstrip("日")
                try:
                    month, day = map(int, fragment.split("."))
                    date(year, month, day)
                except ValueError:
                    return
            if any(int(y)+2018 != year for y in re.findall(r"R(\d+)\.", result[0])):
                return
            # A vote/date column is a strong right boundary but not sufficient
            # when the title is wrapped above or below the number in layout.
            if not raw or number + name not in other:
                continue
            if number + value not in other:
                continue
        elif order and agenda:
            name = ACT.sub("", value)
            if name == value and (not nxt or not BOUNDARY.match(nxt)):
                if nxt or line.replace("◇", "") not in raw_lines:
                    continue
            if not (number + name in other or flat.count(number + name) >= 2):
                continue
        elif indexed and (not order or order.isdigit()):
            name = re.sub(r"(?:[.·…・]{2,}\d+|\d+)$", "", value)
            # An index and the actual numbered document must agree exactly.
            if flat.count(number + name) < 2:
                if name != value or not nxt or not BOUNDARY.match(nxt) or number + name not in other:
                    continue
        else:
            continue
        if _safe(name, year):
            rows[number].add(name)

    if not rows or len(rows) > 400 or any(len(titles) != 1 for titles in rows.values()):
        return
    meetings = {m[0] for m in MEETING.finditer(header)}
    session = next(iter(meetings)) if len(meetings) == 1 else f"{year}年議会資料"
    return dict(url=page["url"], year=year, session=session,
                rows=[[n, next(iter(titles)), ""] for n, titles in rows.items()])


def repeated_agenda(page, ward):
    """Cross-check individual agenda entries across distinct pages of a plenary record."""
    if not page.get("pdf") or page.get("method")!="text" or page.get("more"):
        return
    text=page.get("text","")
    count=page.get("pageCount")
    if (type(count) is not int or not 2<=count<=240 or len(text)>800000
            or text.count("\f")!=count or not text.rstrip(" \r\n").endswith("\f")
            or "\ufffd" in text or "\x00" in text):
        return
    label=normalize(page.get("label",""))
    local=normalize(ward["name"])
    if not local or not page["url"].startswith("https://"):
        return
    lines=[normalize(t) for t in text.split("\f")[:-1]]
    front="".join(lines)[:9000]
    header,mark,_=front.partition("議事日程")
    owner=re.compile(r"(?:^|[^一-龥ぁ-んァ-ヶ]|年|月|日|回|定例会|臨時会)"+re.escape(local)+"議会")
    if not mark or not re.search("定例会|臨時会",header) or not owner.search(header):
        return
    if re.search(r"委員会(?:会議録|議事録)|模擬|子ども|こども|協議会|未定稿|速報|議会だより|訂正前|広域連合|組合議会",header[:220]+label):
        return
    years=explicit_year(header[:350])
    if len(years)!=1 or explicit_year(label)-years:
        return
    year=next(iter(years))
    agenda_years={int(n)+2018 for n in re.findall(r"議事日程(?:\(第\d+号\))?令和(\d+)年\d+月", "".join(lines))}
    if agenda_years-years:
        return
    entries=defaultdict(lambda:defaultdict(set))
    primary=set()
    # Only complete items bounded by a proposer or the next agenda heading.
    pattern=re.compile(r"日程第\d{1,3}(議案第\d{1,4}号)([^。○◎◇◆※…]{5,130}?について)(?=\((?:市長|町長|村長|区長|知事)提出\)|日程第\d)")
    for i,line in enumerate(lines):
        for m in pattern.finditer(line):
            n,name=m.groups()
            if "日程第" in name or "議案第" in name or not _safe(name,year):
                continue
            entries[n][name].add(i)
            if "議事日程" in line[:m.start()] and "○議長" not in line[:m.start()]:
                primary.add((n,name))
    rows=[[n,t,""] for n,options in entries.items() if len(options)==1
          for t,indices in options.items() if len(indices)>=2 and (n,t) in primary]
    if rows:
        return dict(url=page["url"],year=year,session=f"{year}年会議録・議事日程",rows=rows)
