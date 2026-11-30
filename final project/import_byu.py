"""Discover and cache the complete published BYU devotional archive."""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from byu_source import ARCHIVE_URL, discover_devotional_urls, fetch_devotional, transcript_filename, write_transcript
from settings import PROJECT_DIR


DEFAULT_OUTPUT_ROOT = PROJECT_DIR / "byu_speeches"
DEFAULT_MANIFEST = PROJECT_DIR / "byu_devotionals.json"
DEFAULT_URL_CACHE = PROJECT_DIR / "byu_devotional_urls.json"


def cached_transcript(path: Path, url: str) -> bool:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("url") == url
    except (OSError, ValueError):
        return False


def devotional_urls(path: Path, refresh: bool) -> list[str]:
    if path.exists() and not refresh:
        urls = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(urls, list) and urls:
            return urls
    urls = discover_devotional_urls()
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(urls, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
    return urls


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--url-cache", type=Path, default=DEFAULT_URL_CACHE)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--discover-only", action="store_true")
    parser.add_argument("--refresh-discovery", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if args.retries < 1:
        parser.error("--retries must be at least 1")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")

    urls = devotional_urls(args.url_cache, args.refresh_discovery)
    if args.limit:
        urls = urls[: args.limit]
    print(f"Discovered {len(urls)} BYU devotional pages")
    if args.discover_only:
        return 0

    args.output_root.mkdir(parents=True, exist_ok=True)
    available = {}
    unavailable = []
    pending = []
    for url in urls:
        path = args.output_root / transcript_filename(url)
        if not args.refresh and cached_transcript(path, url):
            available[url] = path
        else:
            pending.append((url, path))
    print(f"Using {len(available)} cached transcripts; downloading {len(pending)} pages")

    failures = []
    completed = len(available)
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(fetch_devotional, url, args.retries): (url, path)
            for url, path in pending
        }
        for future in as_completed(futures):
            url, path = futures[future]
            try:
                speech = future.result()
                if speech is None:
                    unavailable.append(url)
                else:
                    write_transcript(path, speech)
                    available[url] = path
            except Exception as error:
                failures.append((url, str(error)))
            completed += 1
            if completed % 25 == 0 or completed == len(urls):
                print(f"Processed {completed}/{len(urls)} devotional pages", flush=True)

    if failures:
        print("Some devotional pages failed:")
        for url, reason in failures:
            print(f"- {url}: {reason}")
        print("Leaving the existing manifest unchanged; rerun to resume from cached transcripts.")
        return 1

    entries = [
        {
            "url": url,
            "file": available[url].relative_to(args.manifest.parent).as_posix(),
        }
        for url in urls
        if url in available
    ]
    manifest = {
        "archive_url": ARCHIVE_URL,
        "discovered": len(urls),
        "available": len(entries),
        "unavailable": unavailable,
        "entries": entries,
    }
    temporary_manifest = args.manifest.with_suffix(".json.tmp")
    temporary_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary_manifest.replace(args.manifest)
    print(f"Cached {len(entries)} transcripts; {len(unavailable)} had no published text")
    print(f"Wrote manifest to {args.manifest}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
