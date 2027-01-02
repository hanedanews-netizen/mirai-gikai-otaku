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
    if duplicate_alias(candidate,[doc]):
        raise ValueError("ambiguous register alias")
    merged=merge(candidate,[doc],day)
    validate(merged)
    return merged
