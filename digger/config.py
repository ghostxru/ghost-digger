from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

PROFILES_PATH = Path("digger_profiles.json")
STATE_PATH = Path("digger_state.json")
DOWNLOAD_DIR = Path("downloads")
DEFAULT_PROFILE = "google"

Profile = dict[str, Any]

_BLOCK_HOSTS = [
    "google-analytics.com", "googletagmanager.com", "doubleclick.net", "facebook.com",
    "clarity.ms", "tiktok.com", "bing.com", "wootric.com", "ecs.us-west-2.on.aws",
    "bzrcdn.openai.com",
]

_BASE: Profile = {
    "start_url": "https://www.google.com/",
    "login_url": "",
    "referer": "",
    "origin": "",
    "auth_localstorage_key": "",
    "title_selectors": ["iframe[title]", r"div.line-\[21\.79px\]", "h1", "meta[property='og:title']"],
    "allow_hosts": [],
    "block_hosts": _BLOCK_HOSTS,
    "url_include": [r"\.m3u8(\?|$)", "stamped-pdf", r"\.pdf(\?|$)"],
    "url_exclude": [
        "embed/videos/", "master_audio", "master_top", r"master_\d+p", r"media\.m3u8",
        r"[?&]st=(audio|video)(&|$)", "cdn-cgi",
    ],
    "only_master_hls": True,
    "capture_pdfs": True,
    "capture_embeds": True,
    "auto_login": False,
    "login_email_selector": "input[name='email'], input[type='email']",
    "login_password_selector": "input[name='password'], input[type='password']",
    "login_button_text": "Entrar",
}

DEFAULT_PROFILES: dict[str, Profile] = {
    DEFAULT_PROFILE: _BASE,
}


def load_profiles(path: Path = PROFILES_PATH) -> dict[str, Profile]:
    profiles = copy.deepcopy(DEFAULT_PROFILES)
    if not path.exists():
        save_profiles(profiles, path)
        return profiles
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        path.replace(path.with_suffix(".json.bak"))
        return profiles
    if isinstance(saved, dict):
        for name, values in saved.items():
            if isinstance(values, dict):
                profiles[name] = {**copy.deepcopy(_BASE), **values}
    return profiles


def save_profiles(profiles: dict[str, Profile], path: Path = PROFILES_PATH) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(profiles, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
