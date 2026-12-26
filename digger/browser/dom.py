"""Inspeção do DOM via Playwright."""
from __future__ import annotations

from typing import Any

from playwright.sync_api import Page

from ..core.media import extract_media_id, is_useful_title, normalize_embed_url

_IFRAMES_JS = """
() => Array.from(document.querySelectorAll('iframe'), el => ({
    src: el.getAttribute('src') || el.src || '',
    title: (el.getAttribute('title') || '').trim(),
}))
"""


def collect_iframe_titles(page: Page) -> dict[str, Any]:
    """Coleta títulos de iframes, mapas por URL/ID e embeds de vídeo."""
    result: dict[str, Any] = {"embeds": [], "by_url": {}, "by_id": {}, "page_iframe_title": ""}
    seen: set[str] = set()

    def add_embed(embed: dict[str, str] | None) -> None:
        if embed and embed["url"] not in seen:
            seen.add(embed["url"])
            result["embeds"].append(embed)

    def remember(url: str, title: str) -> None:
        result["by_url"][url] = title
        media_id = extract_media_id(url)
        if media_id:
            result["by_id"][media_id] = title

    try:
        frames = page.evaluate(_IFRAMES_JS) or []
    except Exception:
        frames = []
    for frame in frames:
        src, title = frame.get("src", ""), (frame.get("title") or "").strip()
        embed = normalize_embed_url(src, title=title)
        if is_useful_title(title):
            result["page_iframe_title"] = result["page_iframe_title"] or title
            for url in (src, embed["url"] if embed else ""):
                if url:
                    remember(url, title)
        add_embed(embed)

    for frame in page.frames:
        if frame.url and frame.url not in result["by_url"]:
            add_embed(normalize_embed_url(frame.url))
    return result


def read_page_title(page: Page, selectors: list[str], iframe_title: str = "") -> str:
    if is_useful_title(iframe_title):
        return iframe_title.strip()
    for selector in selectors or []:
        if not (selector or "").strip():
            continue
        try:
            loc = page.locator(selector.strip()).first
            if not loc.count():
                continue
            tag = loc.evaluate("el => el.tagName.toLowerCase()")
            if tag == "meta":
                value = loc.get_attribute("content")
            elif tag == "iframe":
                value = loc.get_attribute("title")
            else:
                value = loc.inner_text(timeout=600)
            if is_useful_title((value or "").strip()):
                return value.strip()
        except Exception:
            continue
    try:
        title = (page.title() or "").strip()
    except Exception:
        return ""
    return title.split("|")[0].strip() if title.lower() != "google" else ""
