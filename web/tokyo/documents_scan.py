"""Local-only table extraction. Incomplete pages never form a candidate batch."""
import csv
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

CPU = threading.BoundedSemaphore(2)
END = time.monotonic() + 115 * 60
AGENDA = re.compile(r"議案|議決|採決|審議結果|付議|議事事件|会議結果|可決|臨時会|定例会")
def clean(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC",value or ""))


def expand_table(table):
    """Resolve actual HTML spans. Do not invent merged titles or bill numbers."""
    rows = []
    pending = {}
    for tr in table.select("tr"):
        row = {i:v for i,(v,n) in pending.items()}
        pending = {i:(v,n-1) for i,(v,n) in pending.items() if n>1}
        x=0
        for cell in tr.find_all(["td","th"],recursive=False):
            while x in row:x+=1
            h,w=(int(cell.get(attr,"1")) for attr in ("rowspan","colspan"))
            if not 1<=h<=600 or not 1<=w<=100 or x+w>150:
                raise ValueError("invalid span")
            text=clean(cell.get_text(" ",strip=True))
            for col in range(x,x+w):
                if col in row:raise ValueError("overlapping cells")
                row[col]=text
                if h>1:pending[col]=(text,h-1)
            x+=w
        if row and any(row.values()):
            if sorted(row)!=list(range(len(row))):raise ValueError("cell gap")
            rows.append([row[i] for i in range(len(row))])
        if len(rows)>3000:raise ValueError("large table")
    if pending:raise ValueError("truncated rowspan")
    return rows


def command(args,timeout=35):
    return subprocess.run(args,check=True,capture_output=True,timeout=timeout,
        env={**os.environ,"LC_ALL":"C","OMP_THREAD_LIMIT":"1"}).stdout.decode("utf8","strict")


def grid_worker(filename):
    # Run PDF parsing out of process with fixed memory/time bounds.
    import resource
    resource.setrlimit(resource.RLIMIT_AS,(900*1024**2,900*1024**2))
    import pdfplumber
    tables=[]
    with pdfplumber.open(filename) as pdf:
        for page in pdf.pages:
            if len(page.lines)+len(page.rects)>6000:raise ValueError("dense PDF")
            section=page.extract_tables()
            if not section:return []
            tables.extend([[[clean(c) for c in row] for row in t] for t in section])
            page.close()
    return tables


def ocr_page(path,n,scale,psm):
    prefix=path.parent/"image"
    command(["pdftoppm","-f",str(n),"-l",str(n),"-singlefile","-scale-to",str(scale),
             "-gray","-png",str(path),str(prefix)],40)
    data=command(["tesseract",str(prefix)+".png","stdout","-l","jpn","--psm",str(psm),"tsv"],50)
    lines={}
    scores=[]
    for word in csv.DictReader(io.StringIO(data),delimiter="\t",quoting=csv.QUOTE_NONE):
        if word["level"]!="5" or not word["text"]:continue
        key=tuple(word[k] for k in ("block_num","par_num","line_num"))
        lines.setdefault(key,[]).append(word["text"])
        scores.append(float(word["conf"]))
    if not scores:return "",0
    return "\n".join("".join(tokens) for tokens in lines.values()),sum(scores)/len(scores)


def reconcile(readings,confidence,size):
    """Keep independent readings private. Distinguish a file match from a row match."""
    if len(readings)!=2 or any(t.count("\f")!=size or not t.endswith("\f") for t in readings):
        raise ValueError("incomplete OCR")
    for left,right in zip(*(value.split("\f")[:-1] for value in readings)):
        if not clean(left) or not clean(right):raise ValueError("empty OCR")
    if confidence>=80 and readings[0]==readings[1] and re.search("[一-龠]",readings[0]):
        return dict(method="ocr-consensus",text=readings[0],pageCount=size)
    # Only keep text locally, for independent comparison with official metadata.
    return dict(method="ocr-review",text=readings[0],alternate=readings[1],
                confidence=confidence,pageCount=size)


def read_pdf(data,label):
    if not data.rstrip().endswith(b"%%EOF"):raise ValueError("incomplete PDF")
    with tempfile.TemporaryDirectory() as tmp:
        file=Path(tmp)/"source.pdf"
        file.write_bytes(data)
        count=re.search(r"^Pages:\s+(\d+)",command(["pdfinfo",str(file)]),re.M)
        if not count or not 1<=int(count[1])<=400:raise ValueError("unknown page count")
        size=int(count[1])
        text=command(["pdftotext","-layout",str(file),"-"])
        pages=text.split("\f")
        if len(pages)!=size+1 or pages[-1].strip() or len(text)>3000000:
            raise ValueError("incomplete PDF pages")
        scan=any(len(re.findall("[一-龠ぁ-んァ-ン]",p))<10 or "�" in p for p in pages[:-1])
        if scan:
            # A complete binary can coexist with unsupported text. Never extract
            # a partial set of bills or a source title from an unreadable file.
            held=dict(method="unreadable",pageCount=size,text="")
            if size>12:return {**held,"reason":"page_limit"}
            with CPU:
                readings=[]
                scores=[]
                first=[]
                for scale,psm in ((2700,6),(2900,4)):
                    parts=[]
                    for n in range(1,size+1):
                        if time.monotonic()>=END:return {**held,"reason":"budget"}
                        value,score=ocr_page(file,n,scale,psm)
                        if score<60 and time.monotonic()<END:
                            # Alternate page segmentation for faint scans. The two
                            # independent readings must still agree before indexing.
                            retry,quality=ocr_page(file,n,3100 if psm==6 else 3200,3 if psm==6 else 11)
                            if quality>score:
                                value,score=retry,quality
                        if n==1:
                            if score<60:return {**held,"reason":"confidence"}
                            first.append(score)
                        parts.append(value)
                        scores.append(score)
                    readings.append("\f".join(parts)+"\f")
                if min(scores)<60:
                    return dict(method="ocr-reference",text=readings[0],alternate=readings[1],
                                confidence=min(first),pageCount=size)
                return reconcile(readings,min(scores),size)
        result=dict(method="text",text=text,pageCount=size)
        header=clean(text[:650])
        if size==1 and len(text)<8000 and re.search(r"議案目録|提出議案一覧|議案件名表|議案一覧|付議事件表",header):
            result["rawOrder"]=command(["pdftotext","-raw",str(file),"-"])
        if (size<=14 and AGENDA.search(header) and re.search(r"議案番号|議案件名|番号.{0,15}(?:件名|議案名|議案等)",header)
                and not re.search("だより|会議録|議事録",header)):
            with CPU:
                try:
                    result["grids"]=json.loads(command([sys.executable,__file__,str(file)],25))
                except (subprocess.SubprocessError,ValueError):
                    result["grids"]=[]
        return result


if __name__=="__main__":
    print(json.dumps(grid_worker(sys.argv[1])))
