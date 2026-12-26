"""Regras puras: nomes, embeds e classificação de URLs."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlparse

GENERIC_IFRAME_TITLES = {"", "vimeo player", "youtube video player", "video player", "player"}
NOT_ACCEPTED = (False, False, False, False)


def compile_patterns(patterns: list[str]) -> list[re.Pattern[str]]:
    compiled = []
    for raw in patterns or []:
        pattern = (raw or "").strip()
        if not pattern:
            continue
        try:
            compiled.append(re.compile(pattern, re.IGNORECASE))
        except re.error:
            compiled.append(re.compile(re.escape(pattern), re.IGNORECASE))
    return compiled


def sanitize_filename(name: str, fallback: str = "item") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', " ", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned[:140] if cleaned else fallback


def is_useful_title(title: str) -> bool:
    t = (title or "").strip()
    return bool(t) and t.lower() not in GENERIC_IFRAME_TITLES


def is_placeholder_title(title: str) -> bool:
    t = (title or "").strip().lower()
    if not t or re.fullmatch(r"(vimeo|youtube)\s+[a-z0-9_-]+", t):
        return True
    return t.endswith((".m3u8", ".pdf")) or t == "stamped-pdf"


def _youtube_id(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if not any(h in host for h in ("youtube.com", "youtube-nocookie.com", "youtu.be")):
        return ""
    vid = ""
    if "youtu.be" in host:
        vid = parsed.path.strip("/").split("/")[0]
    elif "/embed/" in parsed.path:
        vid = parsed.path.split("/embed/", 1)[1].split("/")[0]
    elif "/shorts/" in parsed.path:
        vid = parsed.path.split("/shorts/", 1)[1].split("/")[0]
    elif parsed.path == "/watch":
        vid = (parse_qs(parsed.query).get("v") or [""])[0]
    return re.sub(r"[^A-Za-z0-9_-]", "", vid)


def extract_media_id(raw_url: str) -> str:
    src = (raw_url or "").strip()
    vimeo = re.search(r"(?:player\.vimeo\.com/video|vimeo\.com|vimeocdn\.com)/(\d+)", src, re.IGNORECASE)
    if vimeo:
        return f"vimeo:{vimeo.group(1)}"
    vid = _youtube_id(src)
    return f"youtube:{vid}" if vid else ""


def normalize_embed_url(raw_url: str, title: str = "") -> dict[str, str] | None:
    src = (raw_url or "").strip()
    vimeo = re.search(r"player\.vimeo\.com/video/(\d+)", src, re.IGNORECASE)
    if vimeo:
        kind, vid, label = "vimeo", vimeo.group(1), "Vimeo"
        url = f"https://player.vimeo.com/video/{vid}"
    else:
        vid = _youtube_id(src)
        if not vid:
            return None
        kind, label = "youtube", "YouTube"
        url = f"https://www.youtube.com/watch?v={vid}"
    useful = is_useful_title(title)
    return {
        "kind": kind,
        "url": url,
        "title": title.strip() if useful else f"{label} {vid}",
        "has_title": "1" if useful else "0",
    }


def classify_media(url: str, content_type: str, cfg: dict[str, Any]) -> tuple[bool, bool, bool, bool]:
    """Retorna (aceito, is_master_hls, is_pdf, is_embed)."""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        return NOT_ACCEPTED

    host = parsed.netloc.lower()
    path = parsed.path.lower()
    ct = (content_type or "").lower()

    if any(h.strip().lower() in host for h in cfg.get("block_hosts") or [] if h.strip()):
        return NOT_ACCEPTED
    if cfg.get("capture_embeds", True) and normalize_embed_url(url):
        return True, False, False, True

    allowed = [h.strip().lower() for h in cfg.get("allow_hosts") or [] if h.strip()]
    if allowed and not any(h in host for h in allowed):
        if "stamped-pdf" not in path and "application/pdf" not in ct:
            return NOT_ACCEPTED

    if any(rx.search(url) for rx in compile_patterns(cfg.get("url_exclude") or [])):
        return NOT_ACCEPTED

    is_hls = ".m3u8" in path or "mpegurl" in ct
    if "vimeocdn.com" in host and is_hls:
        st_param = (parse_qs(parsed.query).get("st") or [""])[0].lower()
        if path.endswith("/media.m3u8") or st_param in ("audio", "video"):
            return NOT_ACCEPTED

    is_master = path.endswith("/master.m3u8") if cfg.get("only_master_hls", True) else is_hls
    is_pdf = bool(cfg.get("capture_pdfs", True)) and ("stamped-pdf" in path or "application/pdf" in ct)
    if is_master or is_pdf:
        return True, is_master, is_pdf, False

    if any(rx.search(url) for rx in compile_patterns(cfg.get("url_include") or [])):
        return True, is_hls, is_pdf, False
    return NOT_ACCEPTED
