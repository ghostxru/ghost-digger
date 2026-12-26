"""Leitura da sessão salva pelo Playwright."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

import requests

from ..config import STATE_PATH


def load_auth_from_state(
    origin: str, token_key: str, state_path: Path = STATE_PATH
) -> tuple[str | None, requests.cookies.RequestsCookieJar]:
    jar = requests.cookies.RequestsCookieJar()
    token: str | None = None
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return token, jar

    host = urlparse(origin).netloc.lower() if origin else ""
    for entry in state.get("origins", []):
        url = entry.get("origin", "")
        if (origin and url == origin) or (host and host in url.lower()):
            for item in entry.get("localStorage", []):
                if token_key and item.get("name") == token_key and item.get("value"):
                    token = item["value"]
                    break

    for cookie in state.get("cookies", []):
        domain = (cookie.get("domain") or "").lstrip(".").lower()
        if not host or host in domain or domain in host:
            if cookie.get("name") and cookie.get("value") is not None:
                jar.set(cookie["name"], cookie["value"], domain=domain, path=cookie.get("path", "/"))
    return token, jar
