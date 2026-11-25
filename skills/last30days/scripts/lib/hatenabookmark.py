"""Hatena Bookmark source for last30days (jp-custom).

Uses the public search RSS feed of b.hatena.ne.jp (no key):

- ``/search/text?q=<q>&mode=rss`` redirects to the ``/q/`` search and
  returns an RSS 1.0 (RDF) feed of bookmarked entries matching the query.
  Each item carries ``hatena:bookmarkcount`` (how many users bookmarked the
  entry), ``dc:date`` (first-bookmark date) and ``dc:subject`` tags.

Hatena Bookmark is where Japanese readers collectively mark what is worth
reading, so the bookmark count is the engagement signal and the entry set
itself is a curated cross-section of the Japanese web (news, blogs, Qiita,
Zenn) rather than one platform's posts.

The source is off by default. ``INCLUDE_SOURCES=hatenabookmark`` (or the
alias ``hatebu``) or ``--search hatenabookmark`` turn it on. The feed has no
per-bookmark comments in a stable public shape, so v1 ships counts only.
"""

from __future__ import annotations

import time
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any

from . import http, log
from .relevance import token_overlap_relevance

SEARCH_URL = "https://b.hatena.ne.jp/search/text"

NS = {
    "rss": "http://purl.org/rss/1.0/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "hatena": "http://www.hatena.ne.jp/info/xmlns#",
}
MAX_ITEMS = {"quick": 10, "default": 20, "deep": 40}
SEARCH_RELEVANCE_FLOOR = 0.25
REQUEST_DEADLINE_SECONDS = 20.0


def _log(msg: str) -> None:
    log.source_log("Hatena Bookmark", msg, tty_only=False)


def _text(element: ET.Element, path: str) -> str:
    found = element.find(path, NS)
    return (found.text or "").strip() if found is not None and found.text else ""


def _parse_feed(xml_text: str) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    rows: list[dict[str, Any]] = []
    for item in root.findall("rss:item", NS):
        link = _text(item, "rss:link")
        if not link:
            continue
        count_text = _text(item, "hatena:bookmarkcount")
        try:
            bookmarks = int(count_text)
        except ValueError:
            bookmarks = 0
        rows.append({
            "url": link,
            "title": _text(item, "rss:title"),
            "description": _text(item, "rss:description"),
            "date": _text(item, "dc:date")[:10],
            "bookmarks": bookmarks,
            "subjects": [
                (subject.text or "").strip()
                for subject in item.findall("dc:subject", NS)
                if subject.text
            ],
        })
    return rows


def _in_window(row: dict[str, Any], from_date: str | None, to_date: str | None) -> bool:
    published = str(row.get("date") or "")
    if not published:
        return True
    if from_date and published < from_date:
        return False
    if to_date and published > to_date:
        return False
    return True


def search_hatenabookmark(
    topic: str,
    from_date: str | None = None,
    to_date: str | None = None,
    *,
    depth: str = "default",
    search_query: str | None = None,
) -> dict[str, Any]:
    """Search Hatena Bookmark entries for the topic.

    Returns ``{"entries": [...], "errors": [...]}``. When the fetch or the
    feed parse fails, ``error`` is also set so the run reports a source
    failure instead of a quiet empty result.
    """
    query = (search_query or topic or "").replace('"', " ").strip()
    query = " ".join(query.split())
    entries: list[dict[str, Any]] = []
    errors: list[str] = []
    if not query:
        return {"entries": [], "errors": errors}

    url = f"{SEARCH_URL}?{urllib.parse.urlencode({'q': query, 'mode': 'rss'})}"
    try:
        raw = http.request(
            "GET", url, timeout=15, retries=2, raw=True,
            deadline_monotonic=time.monotonic() + REQUEST_DEADLINE_SECONDS,
            owned_get=True,
        )
        rows = _parse_feed(str(raw))
    except Exception as exc:
        errors.append(f"search: {exc}")
        _log(f"search failed for '{query}': {exc}")
        rows = []
    if rows:
        kept = dropped = 0
        limit = MAX_ITEMS.get(depth, MAX_ITEMS["default"])
        for row in rows:
            if not _in_window(row, from_date, to_date):
                continue
            text = " ".join([row.get("title") or "", row.get("description") or ""])
            if token_overlap_relevance(topic or query, text) < SEARCH_RELEVANCE_FLOOR:
                dropped += 1
                continue
            entries.append(row)
            kept += 1
            if kept >= limit:
                break
        _log(f"search '{query}': kept {kept}, dropped {dropped} off-topic")

    result: dict[str, Any] = {"entries": entries, "errors": errors}
    if errors and not entries:
        result["error"] = "; ".join(errors)
    return result


def parse_hatenabookmark_response(response: dict[str, Any], query: str = "") -> list[dict[str, Any]]:
    """Map Hatena Bookmark entries to engine item dicts (the HN item shape)."""
    items: list[dict[str, Any]] = []
    for entry in response.get("entries") or []:
        bookmarks = int(entry.get("bookmarks") or 0)
        title = str(entry.get("title") or "").strip()
        description = str(entry.get("description") or "").strip()
        text = " ".join([title, description])
        content_score = token_overlap_relevance(query, text) if query else 0.5
        relevance = min(1.0, 0.7 * content_score + min(0.3, bookmarks / 50))
        url = str(entry.get("url") or "")
        items.append({
            "id": url,
            "title": title,
            "url": url,
            "author": "",
            "date": str(entry.get("date") or "")[:10] or None,
            "text": description,
            "engagement": {"bookmarks": bookmarks},
            "relevance": round(relevance, 2),
            "why_relevant": "Hatena Bookmark entry (search)",
            "metadata": {"subjects": entry.get("subjects") or []},
        })
    return items
