"""Extract changed official PDFs for review only. Scans require visual confirmation."""
from pathlib import Path
import os, subprocess, tempfile, re


def extract(data, scan=True):
    with tempfile.TemporaryDirectory() as temp:
        f=Path(temp)/"source.pdf"
        f.write_bytes(data)
        if not scan and not data.rstrip().endswith(b"%%EOF"):
            raise ValueError("partial PDF")
        text=subprocess.run(["pdftotext","-layout",str(f),"-"],capture_output=True,
                            timeout=35,check=True).stdout.decode("utf-8","replace")
        if len(re.findall("[一-龠ぁ-んァ-ン]",text))>60:
            return "text",text
        if not scan:return "unverified-scan",""
        subprocess.run(["pdftoppm","-f","1","-l","8","-scale-to","2700","-png",
                        str(f),str(f.parent/"scan")],timeout=75,check=True)
        result=[]
        for image in sorted(f.parent.glob("scan*.png")):
            p=subprocess.run(["tesseract",str(image),"stdout","-l","jpn","--psm","6"],
                             env=dict(os.environ,OMP_THREAD_LIMIT="1"),timeout=55,capture_output=True,check=True)
            result.append(p.stdout.decode("utf-8","replace"))
        return "ocr-first-8-pages","\n".join(result)
