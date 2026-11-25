"""Qiita source for last30days (jp-custom).

Uses the official Qiita API v2 at qiita.com (no key for reads):

- ``/api/v2/items?query=<query>&per_page=<n>&page=<p>`` returns articles
  matching the Qiita search syntax, newest first. The query carries a
  ``created:>YYYY-MM-DD`` term derived from the run window so the API does
  most of the date filtering; hits are still window-checked locally.

The source is off by default. ``INCLUDE_SOURCES=qiita`` or ``--search qiita``
turn it on. Unauthenticated reads are rate-limited by Qiita (60/hour/IP),
which is ample for this engine's one-fetch-per-run cap.

Engagement is the LGTM count (``likes_count``) plus ``stocks_count``; both
ship on the item payload, so no second call is needed. The payload also
carries the full article body (``body`` / ``rendered_body``); those fields
are dropped at fetch time and never stored.
"""

from __future__ import annotations

import datetime
import time
import urllib.parse
from typing import Any

from . import http, log
from .relevance import token_overlap_relevance

ITEMS_URL = "https://qiita.com/api/v2/items"

PER_PAGE = {"quick": 10, "default": 20, "deep": 30}
PAGES = {"quick": 1, "default": 1, "deep": 2}
# Same bar as the keyless dev.to lane: keeps on-topic hits, drops the loose
# matches a multi-word query returns.
SEARCH_RELEVANCE_FLOOR = 0.25
REQUEST_DEADLINE_SECONDS = 20.0


def _log(msg: str) -> None:
    log.source_log("Qiita", msg, tty_only=False)


def _in_window(article: dict[str, Any], from_date: str | None, to_date: str | None) -> bool:
    published = str(article.get("created_at") or "")[:10]
    if not published:
        return True
    if from_date and published < from_date:
        return False
    if to_date and published > to_date:
        return False
    return True


def _article_text(article: dict[str, Any]) -> str:
    tags = article.get("tags") or []
    names = [
        str(tag.get("name") or "") if isinstance(tag, dict) else str(tag)
        for tag in tags
    ]
    return " ".join([str(article.get("title") or ""), " ".join(names)])


def _slim(article: dict[str, Any]) -> dict[str, Any]:
    """Keep only the fields the engine uses; drop the article body."""
    user = article.get("user") or {}
    return {
        "id": article.get("id"),
        "title": article.get("title"),
        "url": article.get("url"),
        "created_at": article.get("created_at"),
        "likes_count": article.get("likes_count"),
        "stocks_count": article.get("stocks_count"),
        "comments_count": article.get("comments_count"),
        "tags": article.get("tags"),
        "user": {"id": user.get("id")},
    }


def _build_query(words: str, from_date: str | None) -> str:
    query = (words or "").replace('"', " ").strip()
    query = " ".join(query.split())
    if from_date:
        try:
            start = datetime.date.fromisoformat(from_date) - datetime.timedelta(days=1)
            query = f"{query} created:>{start.isoformat()}".strip()
        except ValueError:
            pass
    return query


def search_qiita(
    topic: str,
    from_date: str | None = None,
    to_date: str | None = None,
    *,
    depth: str = "default",
    search_query: str | None = None,
) -> dict[str, Any]:
    """Search Qiita articles for the topic.

    Returns ``{"articles": [...], "errors": [...]}``. When every page fails,
    ``error`` is also set so the run reports a source failure instead of a
    quiet empty result.
    """
    query = _build_query(search_query or topic or "", from_date)
    articles: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    if not query:
        return {"articles": [], "errors": errors}

    per_page = PER_PAGE.get(depth, PER_PAGE["default"])
    pages = PAGES.get(depth, PAGES["default"])
    deadline = time.monotonic() + REQUEST_DEADLINE_SECONDS
    for page in range(1, pages + 1):
        params = {"query": query, "per_page": per_page, "page": page}
        url = f"{ITEMS_URL}?{urllib.parse.urlencode(params)}"
        try:
            data = http.request(
                "GET", url, timeout=15, retries=2,
                deadline_monotonic=deadline, owned_get=True,
            )
        except Exception as exc:
            errors.append(f"page {page}: {exc}")
            _log(f"search failed for '{query}' page {page}: {exc}")
            break
        if not isinstance(data, list):
            errors.append(f"page {page}: unexpected response shape {type(data).__name__}")
            break
        kept = dropped = 0
        for row in data:
            if not isinstance(row, dict) or row.get("id") is None:
                continue
            slim = _slim(row)
            if not _in_window(slim, from_date, to_date):
                continue
            if token_overlap_relevance(topic or query, _article_text(slim)) < SEARCH_RELEVANCE_FLOOR:
                dropped += 1
                continue
            articles.setdefault(str(slim["id"]), slim)
            kept += 1
        _log(f"search '{query}' page {page}: kept {kept}, dropped {dropped} off-topic")
        if len(data) < per_page:
            break

    result: dict[str, Any] = {"articles": list(articles.values()), "errors": errors}
    if errors and not articles:
        result["error"] = "; ".join(errors)
    return result


def parse_qiita_response(response: dict[str, Any], query: str = "") -> list[dict[str, Any]]:
    """Map Qiita articles to engine item dicts (the HN item shape)."""
    items: list[dict[str, Any]] = []
    for article in response.get("articles") or []:
        likes = int(article.get("likes_count") or 0)
        stocks = int(article.get("stocks_count") or 0)
        comments = int(article.get("comments_count") or 0)
        user = article.get("user") or {}
        content_score = token_overlap_relevance(query, _article_text(article)) if query else 0.5
        relevance = min(1.0, 0.7 * content_score + min(0.3, (likes + stocks) / 100))
        tags = article.get("tags") or []
        tag_names = [
            str(tag.get("name") or "") if isinstance(tag, dict) else str(tag)
            for tag in tags
        ]
        items.append({
            "id": str(article.get("id")),
            "title": str(article.get("title") or "").strip(),
            "url": str(article.get("url") or ""),
            "author": str(user.get("id") or ""),
            "date": str(article.get("created_at") or "")[:10] or None,
            "text": "",
            "engagement": {"likes": likes, "stocks": stocks, "comments": comments},
            "relevance": round(relevance, 2),
            "why_relevant": "Qiita article (search)",
            "metadata": {"tags": [name for name in tag_names if name]},
        })
    return items
