"""Zenn source for last30days (jp-custom).

Uses the public JSON endpoint behind zenn.dev search (no key):

- ``/api/articles?search_query=<q>&order=latest&count=<n>`` returns the
  newest matching articles with ``liked_count`` and ``comments_count``.

This endpoint is unofficial (it backs the Zenn website, it is not a
documented public API), so its shape can change without notice. A response
that does not match the expected shape is recorded as a source error rather
than silently returning nothing.

The source is off by default. ``INCLUDE_SOURCES=zenn`` or ``--search zenn``
turn it on. The payload carries no article summary, so relevance is scored
on the title alone.
"""

from __future__ import annotations

import time
import urllib.parse
from typing import Any

from . import http, log
from .relevance import token_overlap_relevance

ARTICLES_URL = "https://zenn.dev/api/articles"
SITE_URL = "https://zenn.dev"

PER_PAGE = {"quick": 10, "default": 20, "deep": 30}
SEARCH_RELEVANCE_FLOOR = 0.25
REQUEST_DEADLINE_SECONDS = 20.0


def _log(msg: str) -> None:
    log.source_log("Zenn", msg, tty_only=False)


def _in_window(article: dict[str, Any], from_date: str | None, to_date: str | None) -> bool:
    published = str(article.get("published_at") or "")[:10]
    if not published:
        return True
    if from_date and published < from_date:
        return False
    if to_date and published > to_date:
        return False
    return True


def search_zenn(
    topic: str,
    from_date: str | None = None,
    to_date: str | None = None,
    *,
    depth: str = "default",
    search_query: str | None = None,
) -> dict[str, Any]:
    """Search Zenn articles for the topic.

    Returns ``{"articles": [...], "errors": [...]}``. When the fetch fails,
    ``error`` is also set so the run reports a source failure instead of a
    quiet empty result.
    """
    query = (search_query or topic or "").replace('"', " ").strip()
    query = " ".join(query.split())
    articles: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    if not query:
        return {"articles": [], "errors": errors}

    params = {
        "search_query": query,
        "order": "latest",
        "count": PER_PAGE.get(depth, PER_PAGE["default"]),
    }
    url = f"{ARTICLES_URL}?{urllib.parse.urlencode(params)}"
    try:
        data = http.request(
            "GET", url, timeout=15, retries=2,
            deadline_monotonic=time.monotonic() + REQUEST_DEADLINE_SECONDS,
            owned_get=True,
        )
    except Exception as exc:
        errors.append(f"search: {exc}")
        _log(f"search failed for '{query}': {exc}")
        data = None
    if data is not None:
        if not isinstance(data, dict) or not isinstance(data.get("articles"), list):
            errors.append(f"unexpected response shape: {type(data).__name__}")
        else:
            kept = dropped = 0
            for row in data["articles"]:
                if not isinstance(row, dict) or row.get("id") is None:
                    continue
                if not _in_window(row, from_date, to_date):
                    continue
                title = str(row.get("title") or "")
                if token_overlap_relevance(topic or query, title) < SEARCH_RELEVANCE_FLOOR:
                    dropped += 1
                    continue
                articles.setdefault(str(row["id"]), row)
                kept += 1
            _log(f"search '{query}': kept {kept}, dropped {dropped} off-topic")

    result: dict[str, Any] = {"articles": list(articles.values()), "errors": errors}
    if errors and not articles:
        result["error"] = "; ".join(errors)
    return result


def parse_zenn_response(response: dict[str, Any], query: str = "") -> list[dict[str, Any]]:
    """Map Zenn articles to engine item dicts (the HN item shape)."""
    items: list[dict[str, Any]] = []
    for article in response.get("articles") or []:
        likes = int(article.get("liked_count") or 0)
        comments = int(article.get("comments_count") or 0)
        bookmarks = int(article.get("bookmarked_count") or 0)
        user = article.get("user") or {}
        title = str(article.get("title") or "").strip()
        content_score = token_overlap_relevance(query, title) if query else 0.5
        relevance = min(1.0, 0.7 * content_score + min(0.3, likes / 50))
        path = str(article.get("path") or "")
        items.append({
            "id": str(article.get("id")),
            "title": title,
            "url": f"{SITE_URL}{path}" if path.startswith("/") else path,
            "author": str(user.get("username") or user.get("name") or ""),
            "date": str(article.get("published_at") or "")[:10] or None,
            "text": "",
            "engagement": {"likes": likes, "comments": comments, "bookmarks": bookmarks},
            "relevance": round(relevance, 2),
            "why_relevant": "Zenn article (search)",
            "metadata": {
                "article_type": article.get("article_type"),
                "emoji": article.get("emoji"),
            },
        })
    return items
