"""Discover and download published BYU devotional transcripts."""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://speeches.byu.edu"
ARCHIVE_URL = f"{BASE_URL}/talks/?event_type=devotional"
USER_AGENT = "CS301R-semantic-search/1.0 (personal course project)"
ARCHIVE_CONFIG = re.compile(r"var speechesArchive=(\{.*?\});</script>")


def canonical_speech_url(url: str) -> str | None:
    parsed = urlparse(urljoin(BASE_URL, url))
    parts = parsed.path.strip("/").split("/")
    if parsed.netloc != "speeches.byu.edu" or len(parts) != 3 or parts[0] != "talks":
        return None
    return f"{BASE_URL}/{'/'.join(parts)}/"


def speech_urls_from_html(html: str) -> list[str]:
    urls = []
    for anchor in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        url = canonical_speech_url(anchor["href"])
        if url and url not in urls:
            urls.append(url)
    return urls


def discover_devotional_urls() -> list[str]:
    session = requests.Session()
    response = session.get(ARCHIVE_URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    match = ARCHIVE_CONFIG.search(response.text)
    if not match:
        raise ValueError("Could not find the BYU Speeches archive configuration")
    config = json.loads(match.group(1))
    urls = speech_urls_from_html(response.text)
    seen = set(urls)
    page = 2
    has_more = config.get("hasMore") == "1"

    while has_more:
        request_data = {
            "action": config["action"],
            "security": config["nonce"],
            "page": page,
            "sort": "newest",
            "year": "",
            "event_type": "devotional",
            "topic": "",
        }
        last_error = None
        for attempt in range(5):
            try:
                response = session.post(
                    config["ajaxUrl"],
                    headers={"User-Agent": USER_AGENT},
                    data=request_data,
                    timeout=30,
                )
                response.raise_for_status()
                break
            except requests.RequestException as error:
                last_error = error
                session.close()
                session = requests.Session()
                if attempt < 4:
                    time.sleep(1 + attempt)
        else:
            raise last_error
        payload = response.json()
        if not payload.get("success"):
            raise ValueError(f"BYU Speeches archive request failed on page {page}")
        data = payload["data"]
        page_urls = speech_urls_from_html(data.get("html", ""))
        new_urls = [url for url in page_urls if url not in seen]
        if not new_urls and data.get("has_more"):
            raise ValueError(f"BYU Speeches archive repeated page {page}")
        urls.extend(new_urls)
        seen.update(new_urls)
        has_more = bool(data.get("has_more"))
        if page % 20 == 0 or not has_more:
            print(f"Discovered {len(urls)} devotional URLs through archive page {page}", flush=True)
        page += 1
        time.sleep(0.1)
    return urls


def transcript_filename(url: str) -> str:
    slug = urlparse(url).path.strip("/").split("/")[-1]
    safe_slug = re.sub(r"[^a-z0-9]+", "-", slug.lower()).strip("-")[:80]
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
    return f"{safe_slug}-{digest}.json"


def fetch_devotional(url: str, retries: int = 3) -> dict | None:
    last_error = None
    for attempt in range(retries):
        try:
            response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
            response.raise_for_status()
            page = BeautifulSoup(response.content, "html.parser")
            body = page.select_one(".individual-speech__content")
            if body is None:
                return None
            paragraphs = [
                node.get_text(" ", strip=True)
                for node in body.find_all(["h2", "h3", "p"])
                if node.get_text(" ", strip=True)
            ]
            if len(" ".join(paragraphs).split()) < 100:
                return None
            title_node = page.select_one("h1.individual-speech__title")
            speaker_node = page.select_one(".individual-speech__speakers")
            date_node = page.select_one(".individual-speech__date")
            if not title_node or not speaker_node:
                raise ValueError(f"Missing title or speaker on {url}")
            return {
                "title": title_node.get_text(" ", strip=True),
                "speaker": speaker_node.get_text(" ", strip=True),
                "date": date_node.get_text(" ", strip=True) if date_node else "",
                "url": url,
                "paragraphs": paragraphs,
            }
        except Exception as error:
            last_error = error
            if attempt + 1 < retries:
                time.sleep(1 + attempt)
    raise last_error


def write_transcript(path: Path, speech: dict) -> None:
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(speech, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
