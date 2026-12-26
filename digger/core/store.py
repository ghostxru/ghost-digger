"""Lista de capturas, sem dependência de interface."""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .media import extract_media_id, is_placeholder_title, is_useful_title, sanitize_filename

CAPTURED, QUEUED, RUNNING, DONE, FAILED = "Capturado", "Na fila", "Baixando", "Concluído", "Falha"


@dataclass
class Capture:
    iid: str
    seq: int
    url: str
    media_id: str
    kind: str
    title: str
    out_dir: Path
    page_url: str = ""
    is_pdf: bool = False
    is_embed: bool = False
    from_iframe: bool = False
    title_locked: bool = False
    status: str = CAPTURED
    detail: str = ""

    @property
    def busy(self) -> bool:
        return self.status in (QUEUED, RUNNING)


class CaptureStore:
    def __init__(self) -> None:
        self.items: dict[str, Capture] = {}
        self.order: list[str] = []
        self.next_seq = 1
        self._ids = itertools.count(1)
        self._removed: list[list[tuple[int, Capture]]] = []

    def __len__(self) -> int:
        return len(self.order)

    def all(self) -> list[Capture]:
        return [self.items[i] for i in self.order]

    def _find(self, url: str, media_id: str, is_embed: bool, pool: list[Capture]) -> Capture | None:
        for item in pool:
            if item.url == url or (media_id and item.media_id == media_id and (item.is_embed or is_embed)):
                return item
        return None

    def add_event(self, ev: dict[str, Any], out_dir: Path) -> tuple[Capture | None, bool]:
        """Aplica um evento de mídia. Retorna (item, é_novo)."""
        url = ev["url"]
        media_id = extract_media_id(url)
        is_embed = bool(ev.get("is_embed"))
        title = (ev.get("title") or "").strip()
        from_iframe = bool(ev.get("from_iframe"))

        existing = self._find(url, media_id, is_embed, list(self.items.values()))
        if existing:
            changed = self.apply_auto_title(existing, title, from_iframe)
            return (existing if changed else None), False
        # a página continua reenviando o mesmo embed: o que foi removido fica removido
        if self._find(url, media_id, is_embed, [c for group in self._removed for _, c in group]):
            return None, False

        kind = (ev.get("embed_kind") or "").upper()
        if not kind:
            kind = "HLS" if ev.get("is_master") else "PDF" if ev.get("is_pdf") else "MÍDIA"
        item = Capture(
            iid=f"m{next(self._ids)}",
            seq=self.next_seq,
            url=url,
            media_id=media_id,
            kind=kind,
            title=title if is_useful_title(title) else urlparse(url).path.split("/")[-1],
            out_dir=out_dir,
            page_url=ev.get("page_url", ""),
            is_pdf=bool(ev.get("is_pdf")),
            is_embed=is_embed,
            from_iframe=from_iframe and is_useful_title(title),
        )
        self.next_seq += 1
        self.items[item.iid] = item
        self.order.append(item.iid)
        return item, True

    def apply_auto_title(self, item: Capture, title: str, from_iframe: bool) -> bool:
        clean = (title or "").strip()
        if not is_useful_title(clean) or item.title_locked or clean == item.title:
            return False
        if not (is_placeholder_title(item.title) or (from_iframe and not item.from_iframe)):
            return False
        item.title = clean
        item.from_iframe = item.from_iframe or from_iframe
        return True

    def title_latest_placeholder(self, title: str, from_iframe: bool) -> Capture | None:
        for item in reversed(self.all()):
            if not item.title_locked and is_placeholder_title(item.title):
                return item if self.apply_auto_title(item, title, from_iframe) else None
        return None

    def rename(self, iid: str, title: str) -> None:
        item = self.items[iid]
        item.title = sanitize_filename(title, fallback=item.title or "item")
        item.title_locked = True

    def set_seq(self, iid: str, seq: int) -> None:
        self.items[iid].seq = max(1, seq)
        self.next_seq = max(self.next_seq, self.items[iid].seq + 1)
        self.order.sort(key=lambda i: self.items[i].seq)

    def reindex(self) -> None:
        for pos, iid in enumerate(self.order, start=1):
            self.items[iid].seq = pos
        self.next_seq = len(self.order) + 1

    def remove(self, iids: list[str]) -> int:
        """Remove itens que não estão em download. Pode ser desfeito."""
        group = [(self.order.index(i), self.items[i]) for i in iids if i in self.items and not self.items[i].busy]
        for _, item in group:
            self.order.remove(item.iid)
            del self.items[item.iid]
        if group:
            self._removed.append(sorted(group, key=lambda pair: pair[0]))
        return len(group)

    def undo_remove(self) -> list[str]:
        if not self._removed:
            return []
        restored = []
        for pos, item in self._removed.pop():
            self.items[item.iid] = item
            self.order.insert(pos, item.iid)
            restored.append(item.iid)
        return restored
