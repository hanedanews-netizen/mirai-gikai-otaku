"""Conservative title-only imports for plenary registers and vertical newsletters."""
import re
from datetime import date
from urllib.parse import urljoin, urlsplit, urldefrag
from archive_titles import valid_name, explicit_year
from integrity import normalize


def official_link(base, href, allowed):
    href = re.sub(r"[\r\n\t]", "", href.strip())
    if not href or "\\" in href or href.startswith("#"):
        return ""
    try:
        p = urlsplit(urldefrag(urljoin(base, href)).url)
        if p.username is not None or not p.hostname or p.port not in (None, 80):
            return ""
        if p.scheme == "http":
            if p.hostname != urlsplit(base).hostname:
                return ""
            p = p._replace(scheme="https", netloc=p.hostname)
        elif p.scheme != "https" or p.port is not None:
            return ""
        url = p.geturl()
        return url if len(url) <= 1200 and allowed(url) else ""
    except ValueError:
        return ""


def register(page, ward):
    if page.get("method") != "text" or not page.get("pdf") or page.get("more"):
        return
    raw, layout = (page.get(k,"") for k in ("rawOrder","text"))
    if not raw or not layout or any(x.count("\f") != page.get("pageCount") for x in (raw,layout)):
        return
    raw, layout = normalize(raw), normalize(layout)
    title = re.match(r"(令和\d{1,2}年(?:\d{1,2}月)?(?:[一-龥ぁ-んァ-ン]+議会)?第\d+回(?:[一-龥ぁ-んァ-ン]+議会)?(?:定例会|臨時会))議決結果", layout)
    if not ward.get("name") or ward["name"] not in layout:
        return
    label=normalize(page.get("label",""))
    if re.search("訂正前|未定稿|模擬|委員会審査|予定|速報",label):return
    if title:
        if title[0] not in raw:
            return
    elif re.match(r"(?:議決)?受理年月日議案番号件名",layout):
        title=re.fullmatch(r"(令和\d{1,2}年(?:[一-龥ぁ-んァ-ン]+議会)?第\d+回(?:定例会|臨時会))議決結果",label)
        if not title:
            return
    else:
        return
    if "議会" in title[1] and ward["name"]+"議会" not in title[1]:
        return
    year = 2018 + int(re.match(r"令和(\d+)",title[1])[1])
    if explicit_year(label) - {year}:
        return
    if not 2019 <= year <= 2099:return
    rows = {}
    for table in page.get("grids",[]):
        if not isinstance(table,list) or not 2 <= len(table) <= 500:
            continue
        if not isinstance(table[0],list):continue
        headers = table[0][:6]
        split = headers == ["議案等番号","","件名","議決月日","表決方法","議決結果"]
        if not split and (headers[:3]!=["受理年月日","議案番号","件名"] or len(headers)!=4 or headers[3] not in ("結果","議決結果")):
            continue
        category = ""
        for cells in table[1:]:
            if not isinstance(cells,list):return
            cells=["" if v is None else v for v in cells]
            if len(cells)!=len(table[0]) or not all(isinstance(c,str) and len(c)<=300 for c in cells):
                return
            first, num, name = cells[:3]
            if first:
                category = first
            if split:
                if category not in ("議案","発議案") or not re.fullmatch(r"第\d+号",num):
                    continue
                stamp = cells[3]
                if not re.fullmatch(r"\d{1,2}/\d{1,2}",stamp) or num+stamp not in raw:
                    continue
                try:date(year,*map(int,stamp.split("/")))
                except ValueError:return
                number = category+num
            else:
                if not re.fullmatch(r"議案第\d+号",num) or num+name not in raw:
                    continue
                receipt=re.fullmatch(r"令和(\d+)年(\d+)月(\d+)日",first)
                if not receipt or int(receipt[1])+2018!=year or first not in raw:
                    continue
                try:date(year,int(receipt[2]),int(receipt[3]))
                except ValueError:return
                number = num
            if not valid_name(name) or name not in raw or num not in layout or name[:6] not in layout:
                continue
            if number in rows and rows[number]!=name:
                return
            rows[number]=name
    if rows:
        return dict(year=year,session=title[1],url=page["url"],rows=[[n,t,""] for n,t in rows.items()])


def vertical_columns(xml):
    """Return words on the same physical page only; never flatten neighbouring bands."""
    import xml.etree.ElementTree as ET
    if len(xml)>3000000 or "<!ENTITY" in xml:
        return []
    try:
        root=ET.fromstring(xml)
        return [[(float(w.get("xMin")),float(w.get("yMin")),normalize(w.text))
                 for w in p.findall(".//{*}word") if w.text and
                 float(w.get("yMax"))-float(w.get("yMin"))>2*(float(w.get("xMax"))-float(w.get("xMin")))]
                for p in root.findall(".//{*}page")]
    except (ET.ParseError,TypeError,ValueError):
        return []


def newsletter(page,ward):
    raw=page.get("rawOrder","").split("\f")
    for i,(words,text) in enumerate(zip(page.get("columns",[]),raw)):
        text=normalize(text)
        m=re.search(r"(令和(\d+)年第\d+回(?:定例会|臨時会))を\d+月\d+日に開会",text[:160])
        if not m or "議会だより" not in text[:60] or "提案された議案" not in text[:180]:
            continue
        if len(words)>1500 or len(re.findall(r"第\d+回(?:定例会|臨時会)",text))!=1:
            continue
        # Only continue to the facing page of the same issue, never join words across pages.
        issue=re.search(r"議会だより第\d+号",text[:60])
        if issue and i+1 < min(len(raw),len(page["columns"])):
            other=normalize(raw[i+1])
            other=re.split("定例会|臨時会|委員会|一般質問|議会報告",other,1)[0]
            if issue[0] in other[:50]:
                return newsletter_rows(page,ward,m,i+1,[(words,text),(page["columns"][i+1],other)])
        return newsletter_rows(page,ward,m,i+1,[(words,text)])


def newsletter_rows(page,ward,m,start,bands):
    rows=[]
    for words,text in bands:
        if len(words)>1500:
            return
        for x,y,value in words:
            if not value.startswith(ward["name"]):
                continue
            for _ in range(6):
                if re.fullmatch(r".{2,55}(?:条例の一部改正|計画の変更|指定管理者の指定)。?",value):
                    name=value.rstrip("。")
                    if valid_name(name) and value in text and not re.search("ため|、|。|について",name):
                        rows.append(["",name,""])
                    break
                adjacent=[w for w in words if 9<=x-w[0]<=20 and abs(y-w[1])<=4]
                if len(adjacent)!=1:
                    break
                x,_,part=adjacent[0]
                value+=part
    if rows:
        year=2018+int(m[2])
        url=page["url"]
        if len(set(t for _,t,_ in rows))!=len(rows):
            return
        if any(s["url"]==url and s["year"]!=year for s in ward.get("sources",[])):
            url=url.split("#")[0]+"#page="+str(start)
        if url:
            return dict(year=year,session=m[1],url=url,rows=rows)


def integrate(ward,doc,day):
    """Upgrade a short caption only on unique same-file evidence."""
    from copy import deepcopy
    from archive_titles import duplicate_alias
    from daily import merge
    from integrity import validate
    candidate=deepcopy(ward)
    for old in candidate.get("titleIndex",[]):
        if old["source"]!=doc["url"] or old["number"]:
            continue
        matches=[(n,t) for n,t,_ in doc["rows"] if n and t==old["name"]+"案"]
        if len(matches)==1:
            old["number"],old["name"]=matches[0]
    # A dated ledger can restart numbering at every sitting. Exclude only
    # independently dated other sittings from the annual ambiguity check.
    held=[]
    if doc.get("ledger"):
        other={s["url"] for s in candidate["sources"] if s["year"]==doc["year"]
               and s["url"]!=doc["url"] and re.fullmatch(r"令和\d+年第\d+回(?:定例会|臨時会)・議案",s["title"])
               and s["title"]!=doc["session"]+"・議案"}
        held=[b for b in candidate.get("titleIndex",[]) if b["source"] in other]
        if held:
            candidate["titleIndex"]=[b for b in candidate["titleIndex"] if b["source"] not in other]
    if duplicate_alias(candidate,[doc]):
        raise ValueError("ambiguous register alias")
    merged=merge(candidate,[doc],day)
    if held:
        merged.setdefault("titleIndex",[]).extend(held)
        positions={(t["source"],t["number"],t["name"]):i for i,t in enumerate(ward["titleIndex"])}
        merged["titleIndex"].sort(key=lambda t:positions.get((t["source"],t["number"],t["name"]),len(positions)))
    validate(merged)
    return merged


def ledger(page,ward):
    """Require agreement of numbered rows in both Poppler text orders."""
    if not page.get("pdf") or page.get("method")!="text" or page.get("more"):
        return
    if re.search("速報|予定|委員会審査|一部抜粋|訂正前",page.get("label","")):
        return
    readings=[]
    for key in ("text","rawOrder"):
        text=page.get(key,"")
        if not text or text.count("\f")!=page.get("pageCount") or "�" in text:
            return
        prefix=normalize(text[:350])
        match=re.match(r"議案処理簿\(令和(\d{1,2})年(\d{1,2})(定|臨)\)議案番号件名提出年月日付託委員会議決年月日議決状況",prefix)
        if not match or not ward.get("name") or ward["name"] not in normalize(text):
            return
        era,seq,kind=match.groups()
        year=2018+int(era)
        session=f"令和{era}年第{seq}回"+("定例会" if kind=="定" else "臨時会")
        if explicit_year(normalize(page.get("label","")))-{year}:
            return
        records={}
        return_to_prior=False
        for sheet in text.split("\f"):
            if return_to_prior:break
            headings=re.findall(r"議案処理簿\(([^)]+)\)",normalize(sheet))
            if any(h!=f"令和{era}年{seq}{kind}" for h in headings):
                return
            current=None
            lines=[line for line in sheet.splitlines() if line.strip()]
            for i,original in enumerate(lines):
                line=normalize(original)
                if i+1<len(lines) and re.fullmatch(r"議案第\d+号.+予算",line) and re.match(r"^\(第\d+号\)\d+\.\d+\.\d+",normalize(lines[i+1])):
                    lines[i+1]=line+normalize(lines[i+1])
                    continue
                # The number can be vertically centred on the second line.
                if i+1<len(lines) and re.match(r"^[一-龥ぁ-んァ-ン]+.*?\d+\.\d+\.\d+",line) and "第" not in line[:5]:
                    following=normalize(lines[i+1])
                    if re.fullmatch(r"議案第\d+号[^0-9]+",following) and not re.search(r"第\d+号",line):
                        parts=re.split(r"(\d+\.\d+\.\d+)",line,1)
                        lines[i+1]=following.split("号",1)[0]+"号"+parts[0]+following.split("号",1)[1]+parts[1]
                        continue
                if not line:continue
                m=re.match(r"^議案第(\d{1,4})号(.+?)(\d{1,2})\.(\d{1,2})\.(\d{1,2})(?!\d)",line)
                if m:
                    n,name,y,month,day=m.groups()
                    if y!=era:return
                    try:stamp=date(year,int(month),int(day))
                    except ValueError:return
                    if n in records:
                        # An earlier filing reprinted after the new business is not new.
                        if stamp<records[n][1]:
                            return_to_prior=True
                            break
                        return
                    current=n
                    records[n]=[name,stamp]
                elif re.match(r"^[一-龥]{0,9}第\d+号|^議案処理簿|^議案番号|^[-―]?\d+[-―]?$",line):
                    current=None
                elif current:
                    records[current][0]+=line
        readings.append((session,records))
    if readings[0][0]!=readings[1][0] or not records or len(records)>500:return
    rows=[]
    for n,(name,_) in records.items():
        if readings[0][1].get(n)!=records[n]:continue
        # Committee names sometimes wrap in a separate column on the same line.
        suffix=re.search(r"(?:条例案|に関する件|を求める件|予算(?:\(第\d+号\))?)([一-龥ァ-ヶー]+(?:対策|調査))$",name)
        if suffix and re.search(r" {8,}"+re.escape(suffix[1])+r" *$",page["text"],re.M):
            name=name[:suffix.start(1)]
        if (valid_name(name) and not re.search(r"議決|第\d+号議案|付託|\d+\.\d+\.\d+|委員会提出",name)
                and re.search(r"(?:予算(?:\(第\d+号\))?|条例案|に関する件|を求める件|同意を求める|の件|について|規約案|の承認|の認定|の同意|の指定|の変更|の締結|の処分|の決定)$",name)):
            rows.append(["議案第"+n+"号",name,""])
    if rows:return dict(year=year,session=session,url=page["url"],rows=rows,ledger=True)


def plenary_minutes(page,ward):
    """A complete agenda line must also appear as a quoted bill in the minutes."""
    if not page.get("pdf") or page.get("method")!="text" or page.get("more"):
        return
    text=page.get("text","")
    if not text or text.count("\f")!=page.get("pageCount") or not ward.get("name"):
        return
    head=re.match(r"(令和(\d+)年第\d+回"+re.escape(ward["name"])+r"議会(?:定例会|臨時会))会議録",normalize(text[:150]))
    if not head or re.search("未定稿|速報|模擬|委員会会議録",text[:200]):return
    year=int(head[2])+2018
    if explicit_year(normalize(page.get("label","")))-{year}:return
    flat=normalize(text)
    rows={}
    for line in text.splitlines():
        m=re.fullmatch(r"[〇○]日程第\d+(議案第\d+号)(.{5,150}(?:について|の件|条例案|予算案))",normalize(line))
        if not m:continue
        n,name=m.groups()
        if not valid_name(name) or n+"「"+name+"」" not in flat or "議案第" in name:continue
        if n in rows and rows[n]!=name:return
        rows[n]=name
    if rows:return dict(year=year,session=head[1],url=page["url"],rows=[[n,t,""] for n,t in rows.items()])
