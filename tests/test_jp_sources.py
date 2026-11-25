"""jp-custom sources: Qiita, Zenn, Hatena Bookmark retrieval and parsing."""

import pytest

from lib import hatenabookmark, qiita, zenn


FROM_DATE = "2026-10-27"
TO_DATE = "2026-11-26"


def _qiita_article(article_id, title, *, created="2026-11-20T10:00:00+09:00", likes=3, stocks=2):
    return {
        "id": article_id,
        "title": title,
        "url": f"https://qiita.com/someone/items/{article_id}",
        "created_at": created,
        "likes_count": likes,
        "stocks_count": stocks,
        "comments_count": 1,
        "tags": [{"name": "ClaudeCode"}],
        "user": {"id": "someone"},
        "body": "# heavy body that must be dropped",
        "rendered_body": "<p>heavy</p>",
    }


class TestQiita:
    def test_search_keeps_on_topic_in_window_and_drops_body(self, monkeypatch):
        rows = [
            _qiita_article("a1", "Claude Code の使い方まとめ"),
            _qiita_article("a2", "Claude Code 入門", created="2026-09-01T10:00:00+09:00"),
            _qiita_article("a3", "Python の基礎文法"),
        ]
        monkeypatch.setattr(qiita.http, "request", lambda *a, **k: rows)
        result = qiita.search_qiita("Claude Code", FROM_DATE, TO_DATE)
        assert [a["id"] for a in result["articles"]] == ["a1"]
        assert "body" not in result["articles"][0]
        assert result["errors"] == []

    def test_search_failure_sets_error(self, monkeypatch):
        def boom(*a, **k):
            raise OSError("network down")

        monkeypatch.setattr(qiita.http, "request", boom)
        result = qiita.search_qiita("Claude Code", FROM_DATE, TO_DATE)
        assert result["articles"] == []
        assert "error" in result

    def test_parse_maps_engagement(self):
        result = {"articles": [_qiita_article("a1", "Claude Code の使い方")]}
        slim = {"articles": [qiita._slim(result["articles"][0])]}
        items = qiita.parse_qiita_response(slim, query="Claude Code")
        assert items[0]["engagement"] == {"likes": 3, "stocks": 2, "comments": 1}
        assert items[0]["author"] == "someone"
        assert items[0]["date"] == "2026-11-20"
        assert items[0]["metadata"]["tags"] == ["ClaudeCode"]


def _zenn_article(article_id, title, *, published="2026-11-20T10:00:00+09:00", likes=7):
    return {
        "id": article_id,
        "title": title,
        "path": f"/someone/articles/slug{article_id}",
        "published_at": published,
        "liked_count": likes,
        "comments_count": 2,
        "bookmarked_count": 1,
        "article_type": "tech",
        "emoji": "📝",
        "user": {"username": "someone"},
    }


class TestZenn:
    def test_search_and_parse(self, monkeypatch):
        payload = {"articles": [
            _zenn_article(1, "Claude Code の検索の考え方"),
            _zenn_article(2, "Claude Code 旧聞", published="2026-08-01T10:00:00+09:00"),
            _zenn_article(3, "料理レシピ集"),
        ]}
        monkeypatch.setattr(zenn.http, "request", lambda *a, **k: payload)
        result = zenn.search_zenn("Claude Code", FROM_DATE, TO_DATE)
        assert [a["id"] for a in result["articles"]] == [1]
        items = zenn.parse_zenn_response(result, query="Claude Code")
        assert items[0]["url"] == "https://zenn.dev/someone/articles/slug1"
        assert items[0]["engagement"]["likes"] == 7

    def test_unexpected_shape_is_an_error(self, monkeypatch):
        monkeypatch.setattr(zenn.http, "request", lambda *a, **k: ["not", "a", "dict"])
        result = zenn.search_zenn("Claude Code", FROM_DATE, TO_DATE)
        assert result["articles"] == []
        assert "error" in result


HATENA_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF
 xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
 xmlns="http://purl.org/rss/1.0/"
 xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:hatena="http://www.hatena.ne.jp/info/xmlns#">
<item rdf:about="https://example.com/claude-code-guide">
<title>Claude Code 完全ガイド</title>
<link>https://example.com/claude-code-guide</link>
<description>Claude Code の使い方を解説する</description>
<dc:date>2026-11-25T17:02:49Z</dc:date>
<dc:subject>テクノロジー</dc:subject>
<hatena:bookmarkcount>42</hatena:bookmarkcount>
</item>
<item rdf:about="https://example.com/old">
<title>Claude Code 旧記事</title>
<link>https://example.com/old</link>
<description>古い</description>
<dc:date>2026-05-01T00:00:00Z</dc:date>
<hatena:bookmarkcount>3</hatena:bookmarkcount>
</item>
</rdf:RDF>
"""


class TestHatenaBookmark:
    def test_search_parses_rss_and_filters_window(self, monkeypatch):
        monkeypatch.setattr(
            hatenabookmark.http, "request", lambda *a, **k: HATENA_RSS,
        )
        result = hatenabookmark.search_hatenabookmark("Claude Code", FROM_DATE, TO_DATE)
        assert len(result["entries"]) == 1
        entry = result["entries"][0]
        assert entry["bookmarks"] == 42
        assert entry["subjects"] == ["テクノロジー"]
        items = hatenabookmark.parse_hatenabookmark_response(result, query="Claude Code")
        assert items[0]["engagement"] == {"bookmarks": 42}
        assert items[0]["date"] == "2026-11-25"

    def test_broken_feed_is_an_error(self, monkeypatch):
        monkeypatch.setattr(
            hatenabookmark.http, "request", lambda *a, **k: "<not xml",
        )
        result = hatenabookmark.search_hatenabookmark("Claude Code", FROM_DATE, TO_DATE)
        assert result["entries"] == []
        assert "error" in result


def test_pipeline_knows_jp_sources():
    from lib import pipeline

    assert {"qiita", "zenn", "hatenabookmark"} <= pipeline.KNOWN_SEARCH_SOURCES
    assert pipeline.SEARCH_ALIAS["hatebu"] == "hatenabookmark"
    for source in ("qiita", "zenn", "hatenabookmark"):
        assert pipeline.MAX_SOURCE_FETCHES[source] == 1
