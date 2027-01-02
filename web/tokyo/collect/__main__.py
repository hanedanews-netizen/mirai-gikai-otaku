"""Run with python -m collect."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

from .collector import Config, collect_one, validate
from .network import Client, Issue


def parser():
    p = argparse.ArgumentParser(description="登録済みの議会原典を収集し、人手確認用のJSONLを作る。")
    p.add_argument("--input", required=True, type=Path, help="1議会1行のUTF-8 JSONL")
    p.add_argument("--output", required=True, type=Path, help="確認用JSONL（完了時に置換）")
    p.add_argument("--cache", required=True, type=Path, help="専用キャッシュディレクトリ")
    p.add_argument("--limit", type=int, default=30, help="1議会あたりの上限。1〜48")
    p.add_argument("--delay", type=float, default=1.5, help="同一ホスト待機秒。下限1")
    p.add_argument("--timeout", type=float, default=15, help="通信タイムアウト秒")
    p.add_argument("--max-seconds", type=float, default=180, help="1議会の処理時間目安")
    p.add_argument("--max-depth", type=int, default=4)
    p.add_argument("--max-bytes", type=int, default=24000000)
    p.add_argument("--max-pages", type=int, default=80)
    p.add_argument("--ocr-pages", type=int, default=8)
    p.add_argument("--ocr", choices=("auto", "off", "always"), default="auto")
    p.add_argument("--allow-host", action="append", help="指定時はシードも含め完全一致のみ。繰り返し可")
    p.add_argument("--no-search-forms", action="store_true", help="公開VOICESフォームへの照会を無効化")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--refresh", action="store_true", help="有効期限内でも差分を照会する")
    g.add_argument("--offline", action="store_true", help="ネットワークを使わず保存済みの結果を読む")
    p.add_argument("--ttl-hours", type=float, default=24)
    return p


def read_rows(path):
    seen = set()
    with path.open(encoding="utf-8-sig") as f:
        for index, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                code = validate(row)["code"]
            except (ValueError, TypeError, RecursionError):
                raise ValueError(f"入力{index}行目が不正です。") from None
            if code in seen:
                raise ValueError(f"入力{index}行目で議会コードが重複しています。")
            seen.add(code)
            yield row
    if not seen:
        raise ValueError("入力データがありません。")


def run(a):
    source, dest, storage = (x.resolve() for x in (a.input, a.output, a.cache))
    if (source == dest or a.output.is_symlink() or
            storage in (source, dest) or storage in source.parents or storage in dest.parents):
        raise ValueError("入力・出力・キャッシュを別々の場所に指定してください。")
    cfg = Config(
        cache_dir=storage, limit=a.limit, max_depth=a.max_depth, max_seconds=a.max_seconds,
        timeout=a.timeout, delay=a.delay, max_bytes=a.max_bytes, max_pages=a.max_pages,
        ocr_pages=a.ocr_pages, ocr=a.ocr, allowed_hosts=a.allow_host, refresh=a.refresh,
        offline=a.offline, ttl_hours=a.ttl_hours, search_forms=not a.no_search_forms)
    rows = list(read_rows(source))  # Validate all before a single request leaves the process.
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".review-", dir=dest.parent)
    counts = Counter()
    client = Client(cfg.cache_dir, cfg.delay, cfg.timeout, cfg.max_bytes)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            for row in rows:
                for rec in collect_one(row, cfg, client=client):
                    counts[rec["status"]] += 1
                    out.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
                out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, dest)
    finally:
        Path(tmp).unlink(missing_ok=True)
    print(json.dumps({"councils": len(rows), "records": sum(counts.values()),
                      "statuses": dict(counts)}, ensure_ascii=False), file=sys.stderr)
    return 0


def main(argv=None):
    try:
        return run(parser().parse_args(argv))
    except KeyboardInterrupt:
        print("中断しました。保存済みキャッシュを利用して再開できます。", file=sys.stderr)
        return 130
    except Issue as e:
        print(e.reason, file=sys.stderr)
        return 2
    except UnicodeError:
        print("入力をUTF-8で読み取れません。", file=sys.stderr)
        return 2
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    except OSError:
        print("入出力に失敗しました。ファイルの種類、権限、空き容量を確認してください。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
