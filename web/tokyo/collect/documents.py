"""Local PDF text and optional Japanese OCR. Retains no raw document files."""
from __future__ import annotations

import functools
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .extract import candidates, normalize
from .network import Issue

_TEXT_LIMIT = 18_000_000
_MAX_HITS = 64
_LIMIT = "時間上限のため残りのページは要確認。"


def _run(args, seconds: float, cwd=None, output_limit=_TEXT_LIMIT) -> bytes:
    if seconds <= 0:
        raise Issue("time_limit", _LIMIT)
    exe = shutil.which(args[0])
    if not exe:
        raise Issue("missing_tool", "必要なPDF処理ツールまたはOCRが未導入。")
    try:
        # Pipe no user command. Limit both execution time and in-memory output.
        with tempfile.TemporaryFile(dir=cwd) as out:
            p = subprocess.run(
                [exe, *args[1:]], stdin=subprocess.DEVNULL, stdout=out,
                stderr=subprocess.DEVNULL, shell=False, check=False, timeout=seconds,
                cwd=cwd, env={**os.environ, "OMP_THREAD_LIMIT": "1", "LC_ALL": "C"})
            if p.returncode:
                raise Issue("parse_error", "文書解析またはOCRに失敗。原本確認が必要。")
            if out.tell() > output_limit:
                raise Issue("too_large", "抽出文字量が上限を超えた。")
            out.seek(0)
            return out.read(output_limit)
    except subprocess.TimeoutExpired:
        raise Issue("timeout", "文書処理が制限時間を超えた。") from None
    except OSError:
        raise Issue("parse_error", "文書処理ツールを起動できなかった。") from None


@functools.lru_cache(maxsize=1)
def languages() -> tuple[str, ...]:
    if not (shutil.which("tesseract") and shutil.which("pdftoppm")):
        return ()
    try:
        data = _run(["tesseract", "--list-langs"], 6, output_limit=20000)
    except Issue:
        return ()
    return tuple(x for x in ("jpn", "jpn_vert") if x in data.decode("utf-8", "replace").splitlines())


def _remaining(end, ceiling):
    return min(ceiling, end - time.monotonic())


def _ocr(filepath: Path, page: int, end: float) -> str:
    tmp = filepath.parent
    lang = languages()
    if not lang:
        raise Issue("ocr_needed", "画像ページの日本語OCR環境が不足。")
    _run(["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile",
          "-gray", "-scale-to", "2300", "-png", filepath.name, "page"],
         _remaining(end, 15), tmp)
    if not (tmp / "page.png").is_file() or (tmp / "page.png").stat().st_size > 13000000:
        raise Issue("parse_error", "OCR用画像を処理できない。")
    page_data = _run(["tesseract", "page.png", "stdout", "-l", "+".join(lang), "--psm", "3"],
                     _remaining(end, 24), tmp, output_limit=1000000)
    return page_data.decode("utf-8", "replace")


def _short(s: str) -> bool:
    return len(re.findall(r"[一-龠々ぁ-んァ-ン]", s)) < 24 or s.count("�") > 5


def _texts(path: Path, count: int, option: str, end: float) -> list[str]:
    data = _run(["pdftotext", "-q", "-enc", "UTF-8", option,
                 "-f", "1", "-l", str(count), path.name, "-"],
                _remaining(end, 32), path.parent)
    pages = data.decode("utf-8", "replace").split("\f")
    return (pages + [""] * count)[:count]


def pdf_document(data: bytes, *, folder: Path, kind: str, mode: str, max_pages: int,
                 ocr_pages: int, end: float) -> dict:
    if not data.startswith(b"%PDF-"):
        raise Issue("parse_error", "PDF形式を確認できない。")
    notes, missing, optical, hits = [], [], [], []
    facilities = []
    chars = 0
    if b"%%EOF" not in data[-2048:]:
        notes.append("PDFの終端を確認できない。")
    with tempfile.TemporaryDirectory(prefix=".pdf-", dir=folder) as tmp:
        path = Path(tmp) / "document.pdf"
        path.write_bytes(data)
        info = _run(["pdfinfo", path.name], _remaining(end, 10), path.parent, 1000000)
        m = re.search(rb"(?m)^Pages:\s+(\d+)\s*$", info)
        if not m or int(m[1]) == 0:
            raise Issue("parse_error", "PDFページ数を確認できない。")
        total = int(m[1])
        count = min(total, max_pages)
        if count < total:
            notes.append(f"ページ上限により{count + 1}ページ目以降は未読。")
        try:
            pages = _texts(path, count, "-layout", end)
        except Issue as exc:
            if exc.status not in ("parse_error", "too_large"):
                raise
            pages = [""] * count
            notes.append(exc.reason)
        # Separate layout and raw text order are useful for vertical newsletters.
        raw = []
        if any(re.search(r"(?:[一-龠ぁ-んァ-ン][ \t]*\n){3}|[付附]\s*帯|帯\s*決", t)
               or kind == "議会だより・別冊" for t in pages):
            try:
                raw = _texts(path, count, "-raw", end)
            except Issue:
                notes.append("別の読み順での再抽出は未完了。")
        attempted = 0
        for number, page in enumerate(pages, 1):
            selected = [("PDF", page)]
            if raw and raw[number - 1] and normalize(raw[number - 1]) != normalize(page):
                selected.append(("PDF・別の読み順", raw[number - 1]))
            if mode == "always" or all(_short(t) for _, t in selected):
                if (mode != "off" and attempted < ocr_pages and time.monotonic() < end
                        and languages()):
                    attempted += 1
                    try:
                        text = _ocr(path, number, end)
                        if normalize(text):
                            selected.append(("OCR", text))
                            optical.append(number)
                        if _short(text):
                            missing.append(number)
                    except Issue as exc:
                        notes.append(exc.reason)
                        missing.append(number)
                else:
                    missing.append(number)
            chars += max(len(normalize(s)) for _, s in selected)
            seen = set()
            for way, value in selected:
                if len(hits) >= _MAX_HITS:
                    break
                for item in candidates(value, number, way, max_hits=_MAX_HITS - len(hits)):
                    pair = (item["term"], item["excerpt"])
                    if pair not in seen:
                        if item.get("topic") == "公共施設":
                            if len(facilities) < _MAX_HITS:
                                facilities.append(item)
                        else:
                            hits.append(item)
                        seen.add(pair)
        hits.extend(facilities[:max(0, _MAX_HITS - len(hits))])
        if missing:
            notes.append("本文が短いか、画像の未読・OCR不足があるページを要確認。")
        if optical:
            notes.append("OCRによる誤読・脱落の可能性あり。原本との照合が必要。")
        if len(hits) >= _MAX_HITS:
            notes.append("候補の抽出件数が上限に達した。")
    return dict(method="PDF+OCR" if optical else "PDF", kind=kind, title="", links=[],
                notes=list(dict.fromkeys(notes)), chars=chars, hits=hits, pages=total,
                scanned_pages=count, ocr_pages=optical, unread_pages=missing,
                partial=bool(missing or count < total))
